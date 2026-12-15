"""Authentication, refresh-token rotation, reuse detection, and password rotation."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    AuthenticationError,
    DomainValidationError,
    InvalidTokenError,
)
from app.core.permissions import ActorContext
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.db.session import transaction_scope
from app.models.user import RefreshToken, User
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService

# Precomputed once so unknown-username logins incur constant-time Argon2id work.
_DUMMY_PASSWORD_HASH = hash_password("DummyTimingConstantPassword2026!")


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class IssuedAuthSession:
    """Output of login or refresh rotation (raw refresh token only passed to cookie setter)."""

    access_token: str
    raw_refresh_token: str
    csrf_token: str
    expires_in: int
    user: User


class AuthService:
    """Orchestrates authentication, rotating refresh tokens, logout, and password updates."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)

    def login(
        self,
        *,
        username: str,
        password: str,
        request_id: str,
        ip_address: str | None = None,
    ) -> IssuedAuthSession:
        """Authenticate username/password, issue JWT + refresh token family, and audit."""
        normalized_username = username.strip().lower()
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            user = self.user_repo.get_by_username(normalized_username)
            if user is None:
                verify_password(password, _DUMMY_PASSWORD_HASH)
                self.audit.record_event(
                    action="LOGIN_FAILED",
                    entity_type="auth",
                    after_data={"username": normalized_username},
                    reason="unknown_username",
                    request_id=request_id,
                    ip_address=ip_address,
                )
                failure_reason: str | None = "Invalid username or password."
            elif not user.is_active:
                verify_password(password, _DUMMY_PASSWORD_HASH)
                self.audit.record_event(
                    action="LOGIN_FAILED",
                    entity_type="user",
                    entity_id=str(user.id),
                    actor_user_id=user.id,
                    actor_role=user.role.value,
                    reason="account_inactive",
                    request_id=request_id,
                    ip_address=ip_address,
                )
                failure_reason = "Invalid username or password."
            elif (
                locked_until := _ensure_utc(user.locked_until)
            ) is not None and locked_until > now:
                verify_password(password, _DUMMY_PASSWORD_HASH)
                self.audit.record_event(
                    action="LOGIN_FAILED",
                    entity_type="user",
                    entity_id=str(user.id),
                    actor_user_id=user.id,
                    actor_role=user.role.value,
                    reason="account_locked",
                    request_id=request_id,
                    ip_address=ip_address,
                )
                failure_reason = "Invalid username or password."
            elif not verify_password(password, user.password_hash):
                user.failed_login_attempts += 1
                if user.failed_login_attempts >= self.settings.max_failed_login_attempts:
                    user.locked_until = now + timedelta(
                        minutes=self.settings.account_lockout_minutes
                    )
                    self.audit.record_event(
                        action="ACCOUNT_LOCKED",
                        entity_type="user",
                        entity_id=str(user.id),
                        actor_user_id=user.id,
                        actor_role=user.role.value,
                        after_data={"failed_login_attempts": user.failed_login_attempts},
                        reason="max_failed_login_attempts_reached",
                        request_id=request_id,
                        ip_address=ip_address,
                    )
                self.audit.record_event(
                    action="LOGIN_FAILED",
                    entity_type="user",
                    entity_id=str(user.id),
                    actor_user_id=user.id,
                    actor_role=user.role.value,
                    reason="invalid_password",
                    request_id=request_id,
                    ip_address=ip_address,
                )
                failure_reason = "Invalid username or password."
            else:
                failure_reason = None
                user.failed_login_attempts = 0
                user.locked_until = None

                family_id = uuid4()
                raw_refresh = generate_refresh_token()
                refresh_row = RefreshToken(
                    user_id=user.id,
                    family_id=family_id,
                    token_hash=hash_refresh_token(raw_refresh),
                    expires_at=now + timedelta(days=self.settings.refresh_token_expire_days),
                )
                self.user_repo.add_refresh_token(refresh_row)

                access_token = create_access_token(
                    subject=str(user.id),
                    role=user.role.value,
                    settings=self.settings,
                )
                csrf_token = generate_refresh_token()
                self.audit.record_event(
                    action="LOGIN_SUCCESS",
                    entity_type="user",
                    entity_id=str(user.id),
                    actor_user_id=user.id,
                    actor_role=user.role.value,
                    after_data={"family_id": str(family_id)},
                    request_id=request_id,
                    ip_address=ip_address,
                )
                issued = IssuedAuthSession(
                    access_token=access_token,
                    raw_refresh_token=raw_refresh,
                    csrf_token=csrf_token,
                    expires_in=self.settings.access_token_expire_minutes * 60,
                    user=user,
                )

        if failure_reason is not None:
            raise AuthenticationError(failure_reason, code="INVALID_CREDENTIALS")
        return issued

    def refresh(
        self,
        *,
        raw_refresh_token: str | None,
        request_id: str,
        ip_address: str | None = None,
    ) -> IssuedAuthSession:
        """Rotate a valid refresh token or revoke the entire family on reuse detection."""
        if not raw_refresh_token or not raw_refresh_token.strip():
            raise InvalidTokenError("Refresh token is missing.")

        now = datetime.now(UTC)
        token_digest = hash_refresh_token(raw_refresh_token)
        error_to_raise: InvalidTokenError | None = None
        issued: IssuedAuthSession | None = None

        with transaction_scope(self.db):
            stored = self.user_repo.get_refresh_token_by_hash(token_digest)
            if stored is None:
                error_to_raise = InvalidTokenError("Invalid or expired refresh token.")
            elif stored.revoked_at is not None:
                # Replay / reuse of a previously rotated or revoked token: revoke whole family!
                revoked_count = self.user_repo.revoke_token_family(stored.family_id, revoked_at=now)
                self.audit.record_event(
                    action="REFRESH_TOKEN_REUSE_DETECTED",
                    entity_type="refresh_token",
                    entity_id=str(stored.family_id),
                    actor_user_id=stored.user_id,
                    after_data={
                        "family_id": str(stored.family_id),
                        "revoked_count": revoked_count,
                    },
                    reason="revoked_refresh_token_reused",
                    request_id=request_id,
                    ip_address=ip_address,
                )
                error_to_raise = InvalidTokenError(
                    "Refresh token reuse detected. Session family has been revoked.",
                    code="TOKEN_REUSE_DETECTED",
                )
            else:
                expires_at = _ensure_utc(stored.expires_at)
                user = self.user_repo.get_by_id(stored.user_id)
                locked_until = _ensure_utc(user.locked_until) if user else None

                if expires_at is None or expires_at <= now:
                    stored.revoked_at = now
                    error_to_raise = InvalidTokenError("Refresh token has expired.")
                elif (
                    user is None
                    or not user.is_active
                    or (locked_until is not None and locked_until > now)
                ):
                    self.user_repo.revoke_token_family(stored.family_id, revoked_at=now)
                    error_to_raise = InvalidTokenError("User session is inactive or locked.")
                else:
                    new_token_id = uuid4()
                    raw_new_refresh = generate_refresh_token()
                    new_refresh_row = RefreshToken(
                        id=new_token_id,
                        user_id=user.id,
                        family_id=stored.family_id,
                        token_hash=hash_refresh_token(raw_new_refresh),
                        expires_at=now + timedelta(days=self.settings.refresh_token_expire_days),
                    )
                    self.user_repo.add_refresh_token(new_refresh_row)
                    stored.revoked_at = now
                    stored.replaced_by_id = new_token_id

                    access_token = create_access_token(
                        subject=str(user.id),
                        role=user.role.value,
                        settings=self.settings,
                    )
                    csrf_token = generate_refresh_token()
                    self.audit.record_event(
                        action="TOKEN_REFRESHED",
                        entity_type="refresh_token",
                        entity_id=str(stored.family_id),
                        actor_user_id=user.id,
                        actor_role=user.role.value,
                        after_data={"family_id": str(stored.family_id)},
                        request_id=request_id,
                        ip_address=ip_address,
                    )
                    issued = IssuedAuthSession(
                        access_token=access_token,
                        raw_refresh_token=raw_new_refresh,
                        csrf_token=csrf_token,
                        expires_in=self.settings.access_token_expire_minutes * 60,
                        user=user,
                    )

        if error_to_raise is not None:
            raise error_to_raise
        if issued is None:  # pragma: no cover - defensive invariant
            raise InvalidTokenError("Unable to refresh session.")
        return issued

    def logout(
        self,
        *,
        raw_refresh_token: str | None,
        actor: ActorContext | None,
        request_id: str,
        ip_address: str | None = None,
    ) -> None:
        """Revoke the active refresh token family on logout and record an audit event."""
        now = datetime.now(UTC)
        with transaction_scope(self.db):
            actor_user_id = actor.user_id if actor else None
            actor_role = actor.role.value if actor else None
            entity_id: str | None = None

            if raw_refresh_token and raw_refresh_token.strip():
                stored = self.user_repo.get_refresh_token_by_hash(
                    hash_refresh_token(raw_refresh_token)
                )
                if stored is not None:
                    self.user_repo.revoke_token_family(stored.family_id, revoked_at=now)
                    actor_user_id = actor_user_id or stored.user_id
                    entity_id = str(stored.family_id)

            self.audit.record_event(
                action="LOGOUT",
                entity_type="auth",
                entity_id=entity_id,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                request_id=request_id,
                ip_address=ip_address,
            )

    def change_password(
        self,
        *,
        actor: ActorContext,
        current_password: str,
        new_password: str,
    ) -> None:
        """Verify current password, rotate to new Argon2id hash, and revoke all sessions."""
        if current_password == new_password:
            raise DomainValidationError("New password must differ from current password.")

        now = datetime.now(UTC)
        with transaction_scope(self.db):
            user = self.user_repo.get_by_id(actor.user_id)
            if user is None or not user.is_active:
                raise AuthenticationError("User account is unavailable.")

            if not verify_password(current_password, user.password_hash):
                self.audit.record_event(
                    action="PASSWORD_CHANGE_FAILED",
                    entity_type="user",
                    entity_id=str(user.id),
                    actor_user_id=user.id,
                    actor_role=user.role.value,
                    reason="invalid_current_password",
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
                failure = AuthenticationError(
                    "Current password is incorrect.",
                    code="INVALID_CURRENT_PASSWORD",
                )
            else:
                failure = None
                user.password_hash = hash_password(new_password)
                revoked_count = self.user_repo.revoke_all_for_user(user.id, revoked_at=now)
                self.audit.record_event(
                    action="PASSWORD_CHANGED",
                    entity_type="user",
                    entity_id=str(user.id),
                    actor_user_id=user.id,
                    actor_role=user.role.value,
                    after_data={"revoked_sessions": revoked_count},
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )

        if failure is not None:
            raise failure
