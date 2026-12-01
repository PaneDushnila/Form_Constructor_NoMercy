from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Author, AuthorSession, Form

ORIGIN = {"Origin": "http://testserver"}


def test_register_upgrades_anonymous_browser_and_preserves_forms(
    api_client: TestClient, db: Session
) -> None:
    created = api_client.post(
        "/api/v1/forms",
        headers=ORIGIN,
        json={"title": "Anonymous draft"},
    )
    assert created.status_code == 201
    form_id = created.json()["id"]

    registered = api_client.post(
        "/api/v1/auth/register",
        headers=ORIGIN,
        json={
            "username": "Alice_One",
            "password": "a sufficiently long password",
            "display_name": "Alice",
        },
    )
    assert registered.status_code == 201, registered.text
    assert registered.json()["username"] == "alice_one"
    assert registered.json()["mode"] == "account"

    profile = api_client.get("/api/v1/auth/me")
    assert profile.status_code == 200
    assert profile.json()["authenticated"] is True
    forms = api_client.get("/api/v1/forms")
    assert forms.status_code == 200
    assert [item["id"] for item in forms.json()["items"]] == [form_id]
    assert (
        db.scalar(select(func.count()).select_from(Form).where(Form.id == form_id)) == 1
    )


def test_login_logout_and_username_uniqueness(api_client: TestClient) -> None:
    registered = api_client.post(
        "/api/v1/auth/register",
        headers=ORIGIN,
        json={"username": "existing", "password": "correct password"},
    )
    assert registered.status_code == 201
    api_client.post("/api/v1/auth/logout", headers=ORIGIN)

    invalid = api_client.post(
        "/api/v1/auth/login",
        headers=ORIGIN,
        json={"username": "existing", "password": "wrong password"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "invalid_credentials"

    login = api_client.post(
        "/api/v1/auth/login",
        headers=ORIGIN,
        json={"username": "EXISTING", "password": "correct password"},
    )
    assert login.status_code == 200

    duplicate = api_client.post(
        "/api/v1/auth/register",
        headers=ORIGIN,
        json={"username": "existing", "password": "another password"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "username_taken"


def test_sessions_can_be_revoked_individually_and_all(
    api_client: TestClient, db: Session
) -> None:
    registered = api_client.post(
        "/api/v1/auth/register",
        headers=ORIGIN,
        json={"username": "sessions_user", "password": "correct password"},
    )
    assert registered.status_code == 201
    author_id = registered.json()["author_id"]

    second_client = TestClient(api_client.app)
    second_login = second_client.post(
        "/api/v1/auth/login",
        headers=ORIGIN,
        json={"username": "sessions_user", "password": "correct password"},
    )
    assert second_login.status_code == 200
    sessions = api_client.get("/api/v1/auth/sessions")
    assert sessions.status_code == 200
    assert len(sessions.json()["items"]) == 2

    other_session = next(
        item for item in sessions.json()["items"] if not item["current"]
    )
    revoked = api_client.delete(
        f"/api/v1/auth/sessions/{other_session['id']}", headers=ORIGIN
    )
    assert revoked.status_code == 204
    assert second_client.get("/api/v1/auth/me").json()["authenticated"] is False

    all_revoked = api_client.post("/api/v1/auth/sessions/revoke-all", headers=ORIGIN)
    assert all_revoked.status_code == 204
    assert api_client.get("/api/v1/auth/me").json()["authenticated"] is False
    assert (
        db.scalar(
            select(func.count())
            .select_from(AuthorSession)
            .where(AuthorSession.author_id == author_id)
        )
        == 2
    )
    second_client.close()


def test_profile_and_password_change_revoke_other_sessions(
    api_client: TestClient, db: Session
) -> None:
    registered = api_client.post(
        "/api/v1/auth/register",
        headers=ORIGIN,
        json={"username": "profile_user", "password": "old password"},
    )
    assert registered.status_code == 201
    second_client = TestClient(api_client.app)
    assert (
        second_client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"username": "profile_user", "password": "old password"},
        ).status_code
        == 200
    )

    changed = api_client.post(
        "/api/v1/auth/password",
        headers=ORIGIN,
        json={"current_password": "old password", "new_password": "new password"},
    )
    assert changed.status_code == 200
    assert second_client.get("/api/v1/auth/me").json()["authenticated"] is False

    author = db.scalar(select(Author).where(Author.username == "profile_user"))
    assert author is not None
    assert author.display_name == "profile_user"
    second_client.close()
