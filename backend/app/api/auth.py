from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import verify_origin
from app.db.dependencies import (
    AuthContext,
    clear_session_cookie,
    get_current_auth_context,
    get_db,
    get_optional_auth_context,
    get_optional_author,
    set_session_cookie,
)
from app.db.models.authors import Author
from app.schemas.auth import (
    AuthProfileResponse,
    AuthSessionListResponse,
    LoginRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)
from app.services.auth import (
    change_password,
    get_profile,
    list_sessions,
    login,
    logout,
    register,
    revoke_all_sessions,
    revoke_session,
    update_profile,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthProfileResponse,
    status_code=201,
    dependencies=[Depends(verify_origin)],
)
def register_endpoint(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    anonymous_author: Annotated[Author | None, Depends(get_optional_author)],
):
    """Create an account or upgrade the current anonymous browser identity."""
    profile, token = register(db, payload, anonymous_author, request)
    request.state.actor_id = profile["author_id"]
    set_session_cookie(response, token)
    return profile


@router.post(
    "/login",
    response_model=AuthProfileResponse,
    dependencies=[Depends(verify_origin)],
)
def login_endpoint(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    profile, token = login(db, payload, request)
    request.state.actor_id = profile["author_id"]
    set_session_cookie(response, token)
    return profile


@router.post(
    "/logout",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(verify_origin)],
)
def logout_endpoint(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    context: Annotated[AuthContext | None, Depends(get_optional_auth_context)],
):
    logout(db, context)
    clear_session_cookie(response)
    response.status_code = 204
    return response


@router.get("/me", response_model=AuthProfileResponse)
def get_me(
    db: Annotated[Session, Depends(get_db)],
    context: Annotated[AuthContext | None, Depends(get_optional_auth_context)],
):
    return get_profile(db, context)


@router.patch(
    "/profile",
    response_model=AuthProfileResponse,
    dependencies=[Depends(verify_origin)],
)
def update_profile_endpoint(
    payload: ProfileUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    context: Annotated[AuthContext, Depends(get_current_auth_context)],
):
    return update_profile(db, context, payload)


@router.post(
    "/password",
    response_model=AuthProfileResponse,
    dependencies=[Depends(verify_origin)],
)
def change_password_endpoint(
    payload: PasswordChangeRequest,
    db: Annotated[Session, Depends(get_db)],
    context: Annotated[AuthContext, Depends(get_current_auth_context)],
):
    change_password(db, context, payload)
    return get_profile(db, context)


@router.get("/sessions", response_model=AuthSessionListResponse)
def get_sessions(
    db: Annotated[Session, Depends(get_db)],
    context: Annotated[AuthContext, Depends(get_current_auth_context)],
):
    return {"items": list_sessions(db, context)}


@router.delete(
    "/sessions/{session_id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(verify_origin)],
)
def revoke_session_endpoint(
    session_id: UUID,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    context: Annotated[AuthContext, Depends(get_current_auth_context)],
):
    current = revoke_session(db, context, str(session_id))
    if current:
        clear_session_cookie(response)
    response.status_code = 204
    return response


@router.post(
    "/sessions/revoke-all",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(verify_origin)],
)
def revoke_all_sessions_endpoint(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    context: Annotated[AuthContext, Depends(get_current_auth_context)],
):
    revoke_all_sessions(db, context)
    clear_session_cookie(response)
    response.status_code = 204
    return response
