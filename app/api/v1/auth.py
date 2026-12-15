"""Authentication API routes: login, refresh rotation, logout, /me, password change."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import (
    get_app_settings,
    get_current_actor,
    get_current_user,
    get_optional_actor,
    verify_cookie_csrf,
)
from app.core.config import Settings
from app.core.logging import request_id_ctx
from app.core.permissions import ActorContext
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    CurrentUserResponse,
    LoginRequest,
    MessageResponse,
    TokenResponse,
)
from app.schemas.user import UserRead
from app.services.auth_service import AuthService, IssuedAuthSession

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request_id_ctx.get() or "unknown"


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _set_auth_cookies(
    response: Response,
    *,
    session: IssuedAuthSession,
    settings: Settings,
) -> None:
    max_age = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=session.raw_refresh_token,
        max_age=max_age,
        path=settings.refresh_cookie_path,
        httponly=True,
        secure=settings.use_secure_cookies,
        samesite=settings.refresh_cookie_samesite,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=session.csrf_token,
        max_age=max_age,
        path=settings.refresh_cookie_path,
        httponly=False,
        secure=settings.use_secure_cookies,
        samesite=settings.refresh_cookie_samesite,
    )


def _clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=settings.refresh_cookie_path,
        secure=settings.use_secure_cookies,
        samesite=settings.refresh_cookie_samesite,
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path=settings.refresh_cookie_path,
        secure=settings.use_secure_cookies,
        samesite=settings.refresh_cookie_samesite,
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate user and issue JWT + HttpOnly refresh cookie",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    """Authenticate credentials without leaking username existence or raw refresh tokens."""
    service = AuthService(db, settings)
    issued = service.login(
        username=payload.username,
        password=payload.password,
        request_id=_request_id(request),
        ip_address=_client_ip(request),
    )
    _set_auth_cookies(response, session=issued, settings=settings)
    return TokenResponse(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        csrf_token=issued.csrf_token,
        user=UserRead.model_validate(issued.user),
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(verify_cookie_csrf)],
    summary="Rotate refresh token cookie and issue new access JWT",
)
def refresh_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    """Rotate refresh token; revoke entire token family if reuse is detected."""
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    service = AuthService(db, settings)
    try:
        issued = service.refresh(
            raw_refresh_token=raw_refresh,
            request_id=_request_id(request),
            ip_address=_client_ip(request),
        )
    except Exception:
        _clear_auth_cookies(response, settings=settings)
        raise

    _set_auth_cookies(response, session=issued, settings=settings)
    return TokenResponse(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        csrf_token=issued.csrf_token,
        user=UserRead.model_validate(issued.user),
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    dependencies=[Depends(verify_cookie_csrf)],
    summary="Revoke refresh token family and clear auth cookies",
)
def logout(
    request: Request,
    response: Response,
    actor: ActorContext | None = Depends(get_optional_actor),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> MessageResponse:
    """Revoke current refresh session and clear cookies."""
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    service = AuthService(db, settings)
    service.logout(
        raw_refresh_token=raw_refresh,
        actor=actor,
        request_id=_request_id(request),
        ip_address=_client_ip(request),
    )
    _clear_auth_cookies(response, settings=settings)
    return MessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=CurrentUserResponse,
    summary="Get authenticated user profile and permissions",
)
def read_current_user(
    user: User = Depends(get_current_user),
    actor: ActorContext = Depends(get_current_actor),
) -> CurrentUserResponse:
    """Return authenticated user profile and effective RBAC permission strings."""
    return CurrentUserResponse(
        user=UserRead.model_validate(user),
        permissions=sorted(perm.value for perm in actor.permissions),
    )


@router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Change authenticated user's password and revoke active sessions",
)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> MessageResponse:
    """Verify current password, update hash, revoke all refresh tokens, and clear cookies."""
    service = AuthService(db, settings)
    service.change_password(
        actor=actor,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    _clear_auth_cookies(response, settings=settings)
    return MessageResponse(message="Password changed successfully. Please sign in again.")
