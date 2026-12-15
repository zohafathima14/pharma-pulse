"""FastAPI dependencies for authentication, RBAC guards, and cookie CSRF checks."""

import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlparse
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    AuthenticationError,
    CsrfValidationError,
    InvalidTokenError,
)
from app.core.logging import request_id_ctx
from app.core.permissions import (
    ActorContext,
    Permission,
    permissions_for_role,
    require_any_permission,
    require_permission,
)
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.repositories.user_repository import UserRepository

_bearer_scheme = HTTPBearer(auto_error=False)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _extract_origin(url_value: str) -> str | None:
    parsed = urlparse(url_value.strip())
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc}".lower()


def get_app_settings(request: Request) -> Settings:
    """Return application settings attached to app state."""
    return request.app.state.settings


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request_id_ctx.get() or "unknown"


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _resolve_user_from_token(
    *,
    token: str,
    db: Session,
    settings: Settings,
) -> User:
    payload = decode_access_token(token, settings)
    try:
        user_id = UUID(payload.sub)
    except ValueError as exc:
        raise InvalidTokenError("Invalid token subject.") from exc

    user = UserRepository(db).get_by_id(user_id)
    now = datetime.now(UTC)
    locked_until = _ensure_utc(user.locked_until) if user else None
    if user is None or not user.is_active or (locked_until is not None and locked_until > now):
        raise AuthenticationError("User account is inactive or unavailable.")
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Authenticate Bearer JWT and load active user from database."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Authentication credentials were not provided.")
    return _resolve_user_from_token(
        token=credentials.credentials,
        db=db,
        settings=settings,
    )


def get_current_actor(
    request: Request,
    user: User = Depends(get_current_user),
) -> ActorContext:
    """Build ActorContext from the authenticated DB user and live role."""
    return ActorContext(
        user_id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions_for_role(user.role),
        request_id=_request_id(request),
        ip_address=_client_ip(request),
    )


def get_optional_actor(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ActorContext | None:
    """Resolve ActorContext if a valid Bearer token is present; otherwise return None."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    try:
        user = _resolve_user_from_token(
            token=credentials.credentials,
            db=db,
            settings=settings,
        )
    except AuthenticationError:
        return None
    return ActorContext(
        user_id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions_for_role(user.role),
        request_id=_request_id(request),
        ip_address=_client_ip(request),
    )


def require_permissions(*permissions: Permission) -> Callable[[ActorContext], ActorContext]:
    """Dependency enforcing that the current actor holds all required permissions."""

    def _dependency(actor: ActorContext = Depends(get_current_actor)) -> ActorContext:
        for perm in permissions:
            require_permission(actor, perm)
        return actor

    return _dependency


def require_any_of(*permissions: Permission) -> Callable[[ActorContext], ActorContext]:
    """Dependency enforcing that the actor holds at least one listed permission."""

    def _dependency(actor: ActorContext = Depends(get_current_actor)) -> ActorContext:
        require_any_permission(actor, *permissions)
        return actor

    return _dependency


def verify_cookie_csrf(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Protect cookie-authenticated endpoints with Origin/Referer and double-submit CSRF checks."""
    allowed_origins = {origin.lower() for origin in settings.cors_allowed_origins}
    server_origin = _extract_origin(str(request.base_url))
    if server_origin:
        allowed_origins.add(server_origin)
    forwarded_proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
    if forwarded_proto in {"http", "https"} and request.base_url.netloc:
        allowed_origins.add(f"{forwarded_proto}://{request.base_url.netloc}".lower())

    origin_header = request.headers.get("Origin")
    referer_header = request.headers.get("Referer")

    if origin_header:
        parsed_origin = _extract_origin(origin_header)
        if parsed_origin is None or parsed_origin not in allowed_origins:
            raise CsrfValidationError("Untrusted request origin.")
    elif referer_header:
        parsed_referer = _extract_origin(referer_header)
        if parsed_referer is None or parsed_referer not in allowed_origins:
            raise CsrfValidationError("Untrusted request referer.")

    csrf_cookie = request.cookies.get(settings.csrf_cookie_name)
    csrf_header = request.headers.get("X-CSRF-Token")
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise CsrfValidationError("Missing or invalid CSRF token.")
