from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import Author, Form, utc_now

ORIGIN = {"Origin": "http://testserver"}


def test_archive_filter_paginates_and_counts_only_owned_matching_forms(
    api_client: TestClient, db: Session
) -> None:
    created = api_client.post(
        "/api/v1/forms", headers=ORIGIN, json={"title": "First active draft"}
    )
    assert created.status_code == 201
    first = db.get(Form, created.json()["id"])
    assert first is not None
    active_ids = {first.id}
    archived_ids: set[str] = set()
    for archived in (False, True):
        for index in range(22):
            published = index % 2 == 0
            form = Form(
                id=str(uuid4()),
                owner_id=first.owner_id,
                title=f"{'Archive' if archived else 'Active'} {index}",
                description="",
                status="published" if published else "draft",
                collection_status="closed" if archived or index % 3 == 0 else "open",
                slug=str(uuid4()) if published else None,
                published_at=utc_now() if published else None,
                archived_at=utc_now() if archived else None,
            )
            db.add(form)
            (archived_ids if archived else active_ids).add(form.id)
    other_author = Author(
        session_token_hash=uuid4().hex * 2, session_expires_at=utc_now()
    )
    db.add_all(
        [
            Form(owner=other_author, title="Other active", description=""),
            Form(
                owner=other_author,
                title="Other archived",
                description="",
                archived_at=utc_now(),
                collection_status="closed",
            ),
        ]
    )
    db.commit()

    for archived, expected_ids in ((False, active_ids), (True, archived_ids)):
        first_page = api_client.get(
            "/api/v1/forms", params={"archived": archived, "limit": 20, "offset": 0}
        )
        second_page = api_client.get(
            "/api/v1/forms", params={"archived": archived, "limit": 20, "offset": 20}
        )
        assert first_page.status_code == second_page.status_code == 200
        first_data, second_data = first_page.json(), second_page.json()
        assert first_data["total"] == second_data["total"] == len(expected_ids)
        assert len(first_data["items"]) == 20
        assert len(second_data["items"]) == len(expected_ids) - 20
        items = first_data["items"] + second_data["items"]
        assert {item["id"] for item in items} == expected_ids
        assert all((item["status"] == "archived") == archived for item in items)
        if not archived:
            assert any(
                item["status"] == "published" and item["collection_status"] == "closed"
                for item in items
            )

    # Omitting the optional filter preserves the original API contract.
    unfiltered = api_client.get("/api/v1/forms?limit=100").json()
    assert unfiltered["total"] == len(active_ids | archived_ids)
    assert {item["id"] for item in unfiltered["items"]} == active_ids | archived_ids


def test_archiving_restoring_and_deleting_update_filtered_lists(
    api_client: TestClient,
) -> None:
    created = api_client.post(
        "/api/v1/forms", headers=ORIGIN, json={"title": "Move between tabs"}
    )
    assert created.status_code == 201
    form_id = created.json()["id"]
    assert api_client.get("/api/v1/forms?archived=false").json()["total"] == 1
    assert api_client.get("/api/v1/forms?archived=true").json()["total"] == 0
    archived = api_client.post(f"/api/v1/forms/{form_id}/archive", headers=ORIGIN)
    assert archived.status_code == 200
    assert api_client.get("/api/v1/forms?archived=false").json()["items"] == []
    archive = api_client.get("/api/v1/forms?archived=true").json()
    assert archive["total"] == 1
    assert archive["items"][0]["id"] == form_id
    assert archive["items"][0]["status"] == "archived"

    restored = api_client.post(f"/api/v1/forms/{form_id}/restore", headers=ORIGIN)
    assert restored.status_code == 200
    assert restored.json()["collection_status"] == "closed"
    assert api_client.get("/api/v1/forms?archived=true").json()["items"] == []
    assert api_client.get("/api/v1/forms?archived=false").json()["total"] == 1

    api_client.post(f"/api/v1/forms/{form_id}/archive", headers=ORIGIN)
    assert (
        api_client.delete(f"/api/v1/forms/{form_id}", headers=ORIGIN).status_code == 204
    )
    assert api_client.get("/api/v1/forms?archived=true").json()["total"] == 0


@pytest.mark.parametrize("archived", ["true", "false"])
def test_filtered_lists_are_empty_without_author(
    api_client: TestClient, archived: str
) -> None:
    response = api_client.get(f"/api/v1/forms?archived={archived}")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_invalid_archive_filter_is_rejected(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/forms?archived=unknown")
    assert response.status_code == 422
