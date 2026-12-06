from __future__ import annotations

import json
import logging
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Answer, Form, Submission
from app.main import _route_template

ORIGIN = {"Origin": "http://testserver"}


@pytest.mark.parametrize(
    "route_path",
    [
        "/public/forms/{slug}/submissions",
        "/api/v1/public/forms/{slug}/submissions",
    ],
)
def test_log_route_template_includes_api_prefix(route_path: str) -> None:
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/public/forms/example/submissions",
            "route": SimpleNamespace(path=route_path),
        }
    )
    assert _route_template(request) == "/api/v1/public/forms/{slug}/submissions"


def _create_published_form(
    client: TestClient, one_response_per_browser: bool = False
) -> tuple[str, str, dict[str, str]]:
    response = client.post(
        "/api/v1/forms",
        headers=ORIGIN,
        json={
            "title": "Product feedback",
            "description": "Tell us what you think",
            "one_response_per_browser": one_response_per_browser,
        },
    )
    assert response.status_code == 201
    assert response.headers["location"] == f"/api/v1/forms/{response.json()['id']}"
    assert "author_session" in client.cookies
    form_id = response.json()["id"]

    ids = {
        "text": str(uuid4()),
        "single": str(uuid4()),
        "multiple": str(uuid4()),
        "rating": str(uuid4()),
        "single_yes": str(uuid4()),
        "single_no": str(uuid4()),
        "multi_a": str(uuid4()),
        "multi_b": str(uuid4()),
    }
    saved = client.put(
        f"/api/v1/forms/{form_id}",
        headers=ORIGIN,
        json={
            "revision": 1,
            "title": "Product feedback",
            "description": "Tell us what you think",
            "questions": [
                {
                    "id": ids["text"],
                    "type": "text",
                    "title": "What worked well?",
                    "required": True,
                },
                {
                    "id": ids["single"],
                    "type": "single_choice",
                    "title": "Would you recommend it?",
                    "required": True,
                    "options": [
                        {"id": ids["single_yes"], "label": "Yes"},
                        {"id": ids["single_no"], "label": "No"},
                    ],
                },
                {
                    "id": ids["multiple"],
                    "type": "multiple_choice",
                    "title": "Which features did you use?",
                    "required": True,
                    "options": [
                        {"id": ids["multi_a"], "label": "Search"},
                        {"id": ids["multi_b"], "label": "Export"},
                    ],
                },
                {
                    "id": ids["rating"],
                    "type": "rating",
                    "title": "Rate the experience",
                    "required": True,
                    "rating_min": 1,
                    "rating_max": 5,
                },
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 2
    published = client.post(
        f"/api/v1/forms/{form_id}/publish",
        headers=ORIGIN,
        json={"revision": 2},
    )
    assert published.status_code == 200, published.text
    assert published.json()["revision"] == 3
    return form_id, published.json()["slug"], ids


def test_duplicate_option_ids_across_questions_are_validation_errors(
    api_client: TestClient,
) -> None:
    created = api_client.post(
        "/api/v1/forms",
        headers=ORIGIN,
        json={"title": "Option ID validation"},
    )
    assert created.status_code == 201
    form_id = created.json()["id"]
    shared_option_id = str(uuid4())
    response = api_client.put(
        f"/api/v1/forms/{form_id}",
        headers=ORIGIN,
        json={
            "revision": 1,
            "title": "Option ID validation",
            "questions": [
                {
                    "id": str(uuid4()),
                    "type": "single_choice",
                    "title": "First",
                    "options": [
                        {"id": shared_option_id, "label": "A"},
                        {"id": str(uuid4()), "label": "B"},
                    ],
                },
                {
                    "id": str(uuid4()),
                    "type": "single_choice",
                    "title": "Second",
                    "options": [
                        {"id": shared_option_id, "label": "C"},
                        {"id": str(uuid4()), "label": "D"},
                    ],
                },
            ],
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_security_headers_and_body_limit(
    api_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    health = api_client.get("/healthz")
    assert health.status_code == 200
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in health.headers["content-security-policy"]

    caplog.set_level(logging.INFO, logger="app.http")
    caplog.clear()
    too_large = api_client.post(
        "/api/v1/forms",
        headers=ORIGIN,
        content=b"x" * (8 * 1024 * 1024 + 1),
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "payload_too_large"
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    # A rejected body never reaches the router. Recent Starlette versions do
    # not expose its route template at this point, so the API group is enough.
    if entry["route"] == "unmatched":
        assert entry["route_group"] == "api"
    else:
        assert entry["route"] == "/api/v1/forms"
    assert entry["error_code"] == "payload_too_large"
    assert entry["request_id"] == too_large.headers["X-Request-ID"]


def test_complete_form_submission_and_results(api_client: TestClient) -> None:
    client = api_client
    form_id, slug, ids = _create_published_form(client, one_response_per_browser=True)

    public_form = client.get(f"/api/v1/public/forms/{slug}")
    assert public_form.status_code == 200
    assert public_form.json()["title"] == "Product feedback"
    assert set(public_form.json()) == {
        "id",
        "title",
        "description",
        "questions",
        "flow",
        "already_submitted",
        "one_response_per_browser",
    }
    assert public_form.json()["already_submitted"] is False
    assert public_form.json()["one_response_per_browser"] is True
    assert "httponly" in public_form.headers["set-cookie"].lower()
    assert public_form.headers["cache-control"] == "no-store"
    assert [
        (step["source"], step["default_target"])
        for step in public_form.json()["flow"]["steps"]
    ] == [
        (ids["text"], ids["single"]),
        (ids["single"], ids["multiple"]),
        (ids["multiple"], ids["rating"]),
    ]

    answers = {
        "respondent_name": "Алексей",
        "answers": [
            {"question_id": ids["text"], "text_value": "Very useful"},
            {"question_id": ids["single"], "option_ids": [ids["single_yes"]]},
            {
                "question_id": ids["multiple"],
                "option_ids": [ids["multi_a"], ids["multi_b"]],
            },
            {"question_id": ids["rating"], "rating_value": 4},
        ],
    }
    headers = {"Idempotency-Key": "request-key-00001"}
    first = client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers=headers,
        json=answers,
    )
    assert first.status_code == 201, first.text
    assert (
        client.get(f"/api/v1/public/forms/{slug}").json()["already_submitted"] is True
    )

    second = client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": "request-key-00003"},
        json=answers,
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_submitted"
    replay = client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers=headers,
        json=answers,
    )
    assert replay.status_code == 200
    assert replay.json() == first.json()

    changed = {
        **answers,
        "answers": [
            {"question_id": ids["text"], "text_value": "A different response"},
            *answers["answers"][1:],
        ],
    }
    conflict = client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers=headers,
        json=changed,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_key_reused"

    summary = client.get(f"/api/v1/forms/{form_id}/results/summary")
    assert summary.status_code == 200, summary.text
    summary_data = summary.json()
    assert summary_data["total_submissions"] == 1
    by_id = {
        question["question_id"]: question for question in summary_data["questions"]
    }
    assert by_id[ids["multiple"]]["answered_count"] == 1
    assert [option["count"] for option in by_id[ids["multiple"]]["options"]] == [1, 1]
    assert by_id[ids["rating"]]["average"] == 4
    assert sum(value["count"] for value in by_id[ids["rating"]]["distribution"]) == 1

    listing = client.get(f"/api/v1/forms/{form_id}/submissions")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["respondent_name"] == "Алексей"
    assert listing.json()["items"][0]["text_preview"] == "Very useful"
    detail = client.get(f"/api/v1/forms/{form_id}/submissions/{first.json()['id']}")
    assert detail.status_code == 200
    assert detail.json()["respondent_name"] == "Алексей"
    assert len(detail.json()["answers"]) == 4
    assert detail.json()["answers"][0]["question_title"] == "What worked well?"


def test_repeatable_form_is_default(api_client: TestClient) -> None:
    form_id, slug, ids = _create_published_form(api_client)
    public = api_client.get(f"/api/v1/public/forms/{slug}")
    assert public.json()["one_response_per_browser"] is False
    assert public.json()["already_submitted"] is False
    assert "form_respondent" not in public.headers.get("set-cookie", "")
    answers = {
        "answers": [
            {"question_id": ids["text"], "text_value": "First"},
            {"question_id": ids["single"], "option_ids": [ids["single_yes"]]},
            {"question_id": ids["multiple"], "option_ids": [ids["multi_a"]]},
            {"question_id": ids["rating"], "rating_value": 4},
        ]
    }
    for key in ("repeatable-key-0001", "repeatable-key-0002"):
        response = api_client.post(
            f"/api/v1/public/forms/{slug}/submissions",
            headers={"Idempotency-Key": key},
            json=answers,
        )
        assert response.status_code == 201, response.text
        assert "form_respondent" not in response.headers.get("set-cookie", "")
    assert (
        api_client.get(f"/api/v1/public/forms/{slug}").json()["already_submitted"]
        is False
    )
    assert api_client.get(f"/api/v1/forms/{form_id}/submissions").json()["total"] == 2


def test_empty_summary_has_zeroes_and_full_rating_distribution(
    api_client: TestClient,
) -> None:
    form_id, _, ids = _create_published_form(api_client)
    summary = api_client.get(f"/api/v1/forms/{form_id}/results/summary")
    assert summary.status_code == 200
    data = summary.json()
    assert data["total_submissions"] == 0
    by_id = {question["question_id"]: question for question in data["questions"]}
    assert by_id[ids["text"]]["skipped_count"] == 0
    assert [option["count"] for option in by_id[ids["single"]]["options"]] == [0, 0]
    assert by_id[ids["rating"]]["average"] is None
    assert [row["value"] for row in by_id[ids["rating"]]["distribution"]] == [
        1,
        2,
        3,
        4,
        5,
    ]


def test_invalid_answers_are_atomic_and_unknown_forms_are_hidden(
    api_client: TestClient, db: Session
) -> None:
    form_id, slug, ids = _create_published_form(api_client)
    invalid = api_client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": "request-key-00002"},
        json={
            "answers": [
                {"question_id": ids["text"], "text_value": "ok"},
                {"question_id": ids["single"], "option_ids": [str(uuid4())]},
                {
                    "question_id": ids["multiple"],
                    "option_ids": [ids["multi_a"]],
                },
                {"question_id": ids["rating"], "rating_value": 7},
            ]
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_answers"
    assert db.scalar(select(func.count()).select_from(Submission)) == 0
    assert db.scalar(select(func.count()).select_from(Answer)) == 0

    another_form, _, _ = _create_published_form(api_client)
    foreign_access = api_client.get(f"/api/v1/forms/{another_form}/results/summary")
    assert foreign_access.status_code == 200
    not_owned = api_client.get(f"/api/v1/forms/{uuid4()}/results/summary")
    assert not_owned.status_code == 404
    assert not_owned.json()["error"]["code"] == "form_not_found"

    draft = api_client.post(
        "/api/v1/forms",
        headers=ORIGIN,
        json={"title": "", "description": ""},
    )
    assert draft.status_code == 201
    hidden = api_client.get(f"/api/v1/public/forms/{draft.json()['id']}")
    assert hidden.status_code == 404
    assert db.scalar(select(Form.status).where(Form.id == form_id)) == "published"


def test_revision_origin_and_author_session_errors(api_client: TestClient) -> None:
    form_id, _, ids = _create_published_form(api_client)
    stale = api_client.put(
        f"/api/v1/forms/{form_id}",
        headers=ORIGIN,
        json={
            "revision": 1,
            "title": "Stale edit",
            "questions": [
                {
                    "id": ids["text"],
                    "type": "text",
                    "title": "stale",
                    "required": False,
                }
            ],
        },
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "form_already_published"

    blocked_origin = api_client.post(
        "/api/v1/forms",
        headers={"Origin": "https://evil.example"},
        json={"title": "blocked"},
    )
    assert blocked_origin.status_code == 403
    assert blocked_origin.json()["error"]["code"] == "origin_forbidden"

    invalid_query = api_client.get("/api/v1/forms?limit=0")
    assert invalid_query.status_code == 422
    assert invalid_query.json()["error"]["code"] == "validation_error"
    assert invalid_query.json()["error"]["details"][0]["path"] == "limit"
    unknown_route = api_client.get("/api/v1/not-a-route")
    assert unknown_route.status_code == 404
    assert unknown_route.json()["error"]["code"] == "not_found"

    anonymous = TestClient(api_client.app)
    empty_list = anonymous.get("/api/v1/forms")
    assert empty_list.status_code == 200
    assert empty_list.json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }
    private = anonymous.get(f"/api/v1/forms/{form_id}")
    assert private.status_code == 401
    assert private.json()["error"]["code"] == "unauthorized"
    other_author = anonymous.post(
        "/api/v1/forms",
        headers=ORIGIN,
        json={"title": "Another author"},
    )
    assert other_author.status_code == 201
    hidden_from_other_author = anonymous.get(f"/api/v1/forms/{form_id}")
    assert hidden_from_other_author.status_code == 404
    anonymous.close()


def test_unpublishable_draft_stays_draft(api_client: TestClient) -> None:
    created = api_client.post(
        "/api/v1/forms",
        headers=ORIGIN,
        json={"title": " ", "description": ""},
    )
    form_id = created.json()["id"]
    response = api_client.post(
        f"/api/v1/forms/{form_id}/publish",
        headers=ORIGIN,
        json={"revision": 1},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "form_not_publishable"
    form = api_client.get(f"/api/v1/forms/{form_id}")
    assert form.status_code == 200
    assert (form.json()["status"], form.json()["revision"], form.json()["slug"]) == (
        "draft",
        1,
        None,
    )


def test_request_logs_exclude_submission_and_session_secrets(
    api_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, slug, ids = _create_published_form(api_client)
    session_token = api_client.cookies.get("author_session")
    caplog.set_level(logging.INFO, logger="app.http")
    caplog.clear()
    idempotency_key = "private-key-123456"
    response = api_client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": idempotency_key},
        json={
            "answers": [
                {"question_id": ids["text"], "text_value": "private respondent answer"},
                {"question_id": ids["single"], "option_ids": [ids["single_yes"]]},
                {
                    "question_id": ids["multiple"],
                    "option_ids": [ids["multi_a"]],
                },
                {"question_id": ids["rating"], "rating_value": 4},
            ]
        },
    )
    assert response.status_code == 201

    messages = [
        record.getMessage() for record in caplog.records if record.name == "app.http"
    ]
    assert len(messages) == 1
    log_entry = json.loads(messages[0])
    assert log_entry["status_code"] == 201
    assert log_entry["route"] == "/api/v1/public/forms/{slug}/submissions"
    assert log_entry["request_id"] == response.headers["X-Request-ID"]
    assert log_entry["action"] == "submission.create"
    assert log_entry["submission_id"] == response.json()["id"]
    assert log_entry["replayed"] is False
    assert log_entry["request_count"] >= 1
    assert log_entry["route_request_count"] >= 1
    assert log_entry["route_avg_duration_ms"] >= 0
    assert "private respondent answer" not in messages[0]
    assert idempotency_key not in messages[0]
    assert session_token not in messages[0]


def test_error_and_audit_logs_use_safe_metadata(
    api_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    form_id, slug, _ = _create_published_form(api_client)
    caplog.set_level(logging.INFO, logger="app.http")
    caplog.clear()

    archived = api_client.post(f"/api/v1/forms/{form_id}/archive", headers=ORIGIN)
    assert archived.status_code == 200
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["request_id"] == archived.headers["X-Request-ID"]
    assert entry["action"] == "form.archive"
    assert entry["form_id"] == form_id
    assert UUID(entry["actor_id"])
    assert slug not in json.dumps(entry)

    caplog.clear()
    invalid = api_client.get("/api/v1/forms?limit=0")
    assert invalid.status_code == 422
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["request_id"] == invalid.headers["X-Request-ID"]
    assert entry["error_code"] == "validation_error"
    assert "limit=0" not in json.dumps(entry)

    caplog.clear()
    bad_login = api_client.post(
        "/api/v1/auth/login",
        headers=ORIGIN,
        json={"username": "missing-account", "password": "private-password"},
    )
    assert bad_login.status_code == 401
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["action"] == "account.login"
    assert entry["error_code"] == "invalid_credentials"
    assert "missing-account" not in json.dumps(entry)
    assert "private-password" not in json.dumps(entry)

    caplog.clear()
    unknown = api_client.get("/api/v1/private-token-like-path")
    assert unknown.status_code == 404
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["route"] == "unmatched"
    assert entry["route_group"] == "api"
    assert "private-token-like-path" not in json.dumps(entry)


def test_first_anonymous_form_logs_its_owner_without_session_token(
    api_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.http")
    caplog.clear()
    created = api_client.post(
        "/api/v1/forms", headers=ORIGIN, json={"title": "Anonymous form"}
    )
    assert created.status_code == 201
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["action"] == "form.create"
    assert entry["created_form_id"] == created.json()["id"]
    assert UUID(entry["actor_id"])
    assert api_client.cookies.get("author_session") not in json.dumps(entry)


def test_client_error_telemetry_rejects_private_details(
    api_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.http")
    caplog.clear()
    event = {"kind": "runtime_error", "area": "editor", "name": "TypeError"}
    response = api_client.post(
        "/api/v1/telemetry/client-errors", headers=ORIGIN, json=event
    )
    assert response.status_code == 204
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["action"] == "client.error"
    assert entry["client_error_kind"] == "runtime_error"
    assert entry["client_error_area"] == "editor"
    assert entry["client_error_name"] == "TypeError"
    assert entry["client_runtime_error_count"] >= 1

    caplog.clear()
    rejected = api_client.post(
        "/api/v1/telemetry/client-errors",
        headers=ORIGIN,
        json={**event, "message": "private respondent answer"},
    )
    assert rejected.status_code == 422
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["error_code"] == "validation_error"
    assert "private respondent answer" not in json.dumps(entry)

    blocked = api_client.post(
        "/api/v1/telemetry/client-errors",
        headers={"Origin": "http://untrusted.example"},
        json=event,
    )
    assert blocked.status_code == 403


def test_unhandled_error_logs_location_without_exception_message(
    api_client: TestClient,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _create_published_form(api_client)
    caplog.set_level(logging.INFO, logger="app.http")
    caplog.clear()

    def fail(**_: object) -> None:
        raise RuntimeError("private respondent answer")

    monkeypatch.setattr("app.api.forms.list_forms", fail)
    with TestClient(api_client.app, raise_server_exceptions=False) as client:
        client.cookies.update(api_client.cookies)
        response = client.get("/api/v1/forms")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    entry = json.loads(
        next(
            record.getMessage()
            for record in caplog.records
            if record.name == "app.http"
        )
    )
    assert entry["status_code"] == 500
    assert entry["request_id"] == response.headers["X-Request-ID"]
    assert entry["error_code"] == "internal_error"
    assert entry["exception_type"] == "RuntimeError"
    assert entry["exception_frames"]
    assert "private respondent answer" not in json.dumps(entry)
