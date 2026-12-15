"""User management service enforcing ADMIN RBAC and account invariants."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictError,
    PermissionDeniedError,
    ResourceNotFoundError,
)
from app.core.permissions import ActorContext, Permission, require_permission
from app.core.security import hash_password
from app.db.session import transaction_scope
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate, UserUpdate
from app.services.audit_service import AuditService


class UserService:
    """Service-layer user lifecycle operations with strict privilege & admin safeguards."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = UserRepository(db)
        self.audit = AuditService(db)

    def list_users(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[list[User], int]:
        """List users (ADMIN only)."""
        require_permission(actor, Permission.USERS_MANAGE)
        return self.repo.list_users(page=page, page_size=page_size)

    def get_user(self, actor: ActorContext, user_id: UUID) -> User:
        """Retrieve a single user by ID (ADMIN only)."""
        require_permission(actor, Permission.USERS_MANAGE)
        user = self.repo.get_by_id(user_id)
        if user is None:
            raise ResourceNotFoundError("User not found.")
        return user

    def create_user(self, actor: ActorContext, data: UserCreate) -> User:
        """Create a new user with Argon2id hashed password and audit trail (ADMIN only)."""
        require_permission(actor, Permission.USERS_MANAGE)
        normalized_username = data.username.strip().lower()

        with transaction_scope(self.db):
            existing = self.repo.get_by_username(normalized_username)
            if existing is not None:
                raise ConflictError("Username already exists.", code="DUPLICATE_USERNAME")

            user = User(
                username=normalized_username,
                full_name=data.full_name,
                password_hash=hash_password(data.password),
                role=data.role,
                is_active=data.is_active,
            )
            self.repo.add_user(user)
            self.audit.record_event(
                action="USER_CREATED",
                entity_type="user",
                entity_id=str(user.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data={
                    "username": user.username,
                    "full_name": user.full_name,
                    "role": user.role.value,
                    "is_active": user.is_active,
                },
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return user

    def update_user(
        self,
        actor: ActorContext,
        target_user_id: UUID,
        data: UserUpdate,
    ) -> User:
        """Update user details, role, or active status while protecting last active ADMIN."""
        require_permission(actor, Permission.USERS_MANAGE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            target = self.repo.get_by_id(target_user_id)
            if target is None:
                raise ResourceNotFoundError("User not found.")

            # Prevent users from changing their own role or deactivating themselves.
            if actor.user_id == target_user_id:
                if data.role is not None and data.role != target.role:
                    raise PermissionDeniedError("Users cannot change their own role.")
                if data.is_active is False:
                    raise ConflictError(
                        "Users cannot deactivate their own account.",
                        code="SELF_DEACTIVATION_FORBIDDEN",
                    )

            before_state = {
                "full_name": target.full_name,
                "role": target.role.value,
                "is_active": target.is_active,
            }

            will_lose_admin_role = (
                target.role == UserRole.ADMIN
                and data.role is not None
                and data.role != UserRole.ADMIN
            )
            will_deactivate_admin = (
                target.role == UserRole.ADMIN and target.is_active and data.is_active is False
            )
            if (will_lose_admin_role or will_deactivate_admin) and (
                self.repo.count_active_admins() <= 1
            ):
                raise ConflictError(
                    "Cannot demote or deactivate the last active ADMIN account.",
                    code="LAST_ADMIN_PROTECTED",
                )

            role_changed = data.role is not None and data.role != target.role
            deactivated = target.is_active and data.is_active is False
            activated = not target.is_active and data.is_active is True

            if data.full_name is not None:
                target.full_name = data.full_name
            if data.role is not None:
                target.role = data.role
            if data.is_active is not None:
                target.is_active = data.is_active

            if role_changed or deactivated:
                self.repo.revoke_all_for_user(target.id, revoked_at=now)

            after_state = {
                "full_name": target.full_name,
                "role": target.role.value,
                "is_active": target.is_active,
            }

            if role_changed:
                self.audit.record_event(
                    action="ROLE_CHANGED",
                    entity_type="user",
                    entity_id=str(target.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data=before_state,
                    after_data=after_state,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
            if deactivated:
                self.audit.record_event(
                    action="USER_DEACTIVATED",
                    entity_type="user",
                    entity_id=str(target.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data=before_state,
                    after_data=after_state,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
            elif activated:
                self.audit.record_event(
                    action="USER_ACTIVATED",
                    entity_type="user",
                    entity_id=str(target.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data=before_state,
                    after_data=after_state,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
            elif not role_changed and before_state != after_state:
                self.audit.record_event(
                    action="USER_UPDATED",
                    entity_type="user",
                    entity_id=str(target.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data=before_state,
                    after_data=after_state,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )

            self.db.flush()
        return target

    def revoke_user_sessions(self, actor: ActorContext, target_user_id: UUID) -> int:
        """Administratively revoke all active refresh tokens for a user (ADMIN only)."""
        require_permission(actor, Permission.USERS_MANAGE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            target = self.repo.get_by_id(target_user_id)
            if target is None:
                raise ResourceNotFoundError("User not found.")

            revoked_count = self.repo.revoke_all_for_user(target.id, revoked_at=now)
            self.audit.record_event(
                action="SESSIONS_REVOKED",
                entity_type="user",
                entity_id=str(target.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data={"revoked_count": revoked_count},
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return revoked_count
