from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Answer, FormVersion, Submission

ORIGIN = {"Origin": "http://testserver"}


def _published_form(client: TestClient) -> tuple[str, str, str, int]:
    created = client.post(
        "/api/v1/forms",
        headers=ORIGIN,
        json={"title": "Lifecycle", "description": ""},
    )
    assert created.status_code == 201
    form = created.json()
    question_id = str(uuid4())
    saved = client.put(
        f"/api/v1/forms/{form['id']}",
        headers=ORIGIN,
        json={
            "revision": form["revision"],
            "title": "Lifecycle",
            "description": "",
            "questions": [
                {
                    "id": question_id,
                    "type": "text",
                    "title": "First question",
                    "required": True,
                }
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    published = client.post(
        f"/api/v1/forms/{form['id']}/publish",
        headers=ORIGIN,
        json={"revision": saved.json()["revision"]},
    )
    assert published.status_code == 200, published.text
    return form["id"], published.json()["slug"], question_id, saved.json()["revision"]


def test_close_reopen_archive_and_delete_results(
    api_client: TestClient, db: Session
) -> None:
    form_id, slug, question_id, _ = _published_form(api_client)
    submitted = api_client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": "lifecycle-key-0001"},
        json={"answers": [{"question_id": question_id, "text_value": "answer"}]},
    )
    assert submitted.status_code == 201

    closed = api_client.post(f"/api/v1/forms/{form_id}/close", headers=ORIGIN)
    assert closed.status_code == 200
    assert closed.json()["collection_status"] == "closed"
    blocked = api_client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": "lifecycle-key-0002"},
        json={"answers": [{"question_id": question_id, "text_value": "blocked"}]},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "collection_closed"

    reopened = api_client.post(f"/api/v1/forms/{form_id}/reopen", headers=ORIGIN)
    assert reopened.status_code == 200
    archived = api_client.post(f"/api/v1/forms/{form_id}/archive", headers=ORIGIN)
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert api_client.get(f"/api/v1/public/forms/{slug}").status_code == 404
    assert api_client.get(f"/api/v1/forms/{form_id}/results/summary").status_code == 200

    restored = api_client.post(f"/api/v1/forms/{form_id}/restore", headers=ORIGIN)
    assert restored.status_code == 200
    assert restored.json()["collection_status"] == "closed"

    deleted = api_client.delete(f"/api/v1/forms/{form_id}", headers=ORIGIN)
    assert deleted.status_code == 204
    assert (
        db.scalar(
            select(func.count())
            .select_from(FormVersion)
            .where(FormVersion.form_id == form_id)
        )
        == 0
    )
    assert (
        db.scalar(
            select(func.count())
            .select_from(Submission)
            .where(Submission.form_id == form_id)
        )
        == 0
    )
    assert (
        db.scalar(
            select(func.count()).select_from(Answer).where(Answer.form_id == form_id)
        )
        == 0
    )


def test_published_edit_creates_version_and_preserves_old_results(
    api_client: TestClient,
) -> None:
    form_id, slug, old_question_id, _ = _published_form(api_client)
    first = api_client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": "version-key-0001"},
        json={"answers": [{"question_id": old_question_id, "text_value": "old"}]},
    )
    assert first.status_code == 201

    draft = api_client.post(f"/api/v1/forms/{form_id}/versions/draft", headers=ORIGIN)
    assert draft.status_code == 200, draft.text
    draft_data = draft.json()
    version_id = draft_data["editing_version_id"]
    new_question_id = str(uuid4())
    updated = api_client.put(
        f"/api/v1/forms/{form_id}/versions/{version_id}",
        headers=ORIGIN,
        json={
            "revision": draft_data["revision"],
            "title": "Lifecycle v2",
            "description": "",
            "questions": [
                {
                    "id": new_question_id,
                    "type": "text",
                    "title": "Second question",
                    "required": True,
                }
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    published = api_client.post(
        f"/api/v1/forms/{form_id}/versions/{version_id}/publish",
        headers=ORIGIN,
        json={"revision": updated.json()["revision"]},
    )
    assert published.status_code == 200, published.text
    assert published.json()["version_number"] == 2

    public = api_client.get(f"/api/v1/public/forms/{slug}")
    assert public.status_code == 200
    assert public.json()["questions"][0]["id"] == new_question_id

    versions = api_client.get(f"/api/v1/forms/{form_id}/versions").json()["items"]
    published_versions = [
        version for version in versions if version["state"] == "published"
    ]
    assert len(published_versions) == 2
    for version in published_versions:
        summary = api_client.get(
            f"/api/v1/forms/{form_id}/versions/{version['id']}/results/summary"
        )
        assert summary.status_code == 200
        if version["version_number"] == 1:
            assert summary.json()["total_submissions"] == 1
            assert summary.json()["questions"][0]["title"] == "First question"
        else:
            assert summary.json()["total_submissions"] == 0
            assert summary.json()["questions"][0]["title"] == "Second question"
