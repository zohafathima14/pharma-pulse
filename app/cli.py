"""Administrative CLI utilities including secure initial ADMIN bootstrap."""

import argparse
import sys
from collections.abc import Sequence
from getpass import getpass

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError, DomainValidationError, ResourceNotFoundError
from app.core.security import hash_password
from app.db.session import build_engine, create_session_factory, transaction_scope
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService


class AdminBootstrapError(Exception):
    """Raised when initial ADMIN bootstrap prerequisites fail."""


def bootstrap_admin(
    db: Session,
    *,
    username: str,
    password: str,
    full_name: str = "System Administrator",
    request_id: str = "cli_bootstrap_admin",
) -> User:
    """Create the initial ADMIN user only when zero active ADMIN accounts exist."""
    normalized_username = username.strip().lower()
    if len(normalized_username) < 3 or len(normalized_username) > 64:
        raise DomainValidationError("Username must be between 3 and 64 characters.")

    cleaned_name = full_name.strip()
    if not cleaned_name:
        raise DomainValidationError("Full name must not be blank.")

    if len(password) < 12 or not password.strip():
        raise DomainValidationError("Admin password must be at least 12 characters long.")

    repo = UserRepository(db)
    audit = AuditService(db)

    with transaction_scope(db):
        if repo.count_active_admins() > 0:
            raise AdminBootstrapError(
                "An active ADMIN account already exists; bootstrap is disabled."
            )
        if repo.get_by_username(normalized_username) is not None:
            raise ConflictError(
                f"Username '{normalized_username}' already exists.",
                code="DUPLICATE_USERNAME",
            )

        admin = User(
            username=normalized_username,
            full_name=cleaned_name,
            password_hash=hash_password(password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        repo.add_user(admin)
        audit.record_event(
            action="ADMIN_BOOTSTRAPPED",
            entity_type="user",
            entity_id=str(admin.id),
            actor_user_id=admin.id,
            actor_role=UserRole.ADMIN.value,
            after_data={
                "username": admin.username,
                "full_name": admin.full_name,
                "role": admin.role.value,
            },
            request_id=request_id,
        )
    return admin


def reset_dev_admin_password(
    db: Session,
    *,
    settings: Settings,
    username: str,
    password: str,
    request_id: str = "cli_dev_reset_admin",
) -> User:
    """Safely reset an existing ADMIN password and clear lockout in development only."""
    if settings.environment != "development":
        raise AdminBootstrapError(
            "Development admin password reset is permitted only when ENVIRONMENT=development."
        )

    normalized_username = username.strip().lower()
    if len(normalized_username) < 3 or len(normalized_username) > 64:
        raise DomainValidationError("Username must be between 3 and 64 characters.")

    if len(password) < 12 or not password.strip():
        raise DomainValidationError("Admin password must be at least 12 characters long.")

    repo = UserRepository(db)
    audit = AuditService(db)

    with transaction_scope(db):
        user = repo.get_by_username(normalized_username)
        if user is None:
            raise ResourceNotFoundError(f"Admin user '{normalized_username}' was not found.")
        if user.role != UserRole.ADMIN:
            raise AdminBootstrapError(f"User '{normalized_username}' is not an ADMIN account.")

        was_locked = user.locked_until is not None or user.failed_login_attempts > 0
        user.password_hash = hash_password(password)
        user.failed_login_attempts = 0
        user.locked_until = None
        revoked_count = repo.revoke_all_for_user(user.id)

        audit.record_event(
            action="DEV_ADMIN_PASSWORD_RESET",
            entity_type="user",
            entity_id=str(user.id),
            actor_user_id=user.id,
            actor_role=UserRole.ADMIN.value,
            after_data={
                "username": user.username,
                "lockout_cleared": was_locked,
                "revoked_refresh_tokens": revoked_count,
            },
            reason="development_cli_admin_reset",
            request_id=request_id,
        )
    return user


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="Pharmacy Stock & Expiry Monitor operational CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Deliberately omit any --password argument so secrets never appear in shell history/ps.
    admin_parser = subparsers.add_parser(
        "create-admin",
        help="Securely bootstrap the initial ADMIN account (prompts for password).",
    )
    admin_parser.add_argument(
        "--username",
        help="Admin username (prompted interactively if omitted).",
    )
    admin_parser.add_argument(
        "--full-name",
        default="System Administrator",
        help="Display name for the initial administrator.",
    )

    reset_parser = subparsers.add_parser(
        "dev-reset-admin",
        help="Development-only reset of an existing ADMIN password and lockout state.",
    )
    reset_parser.add_argument(
        "--username",
        help="Existing ADMIN username (prompted interactively if omitted).",
    )
    return parser


def _prompt_username(provided: str | None) -> str:
    if provided:
        return provided
    return input("Admin username: ")


def _prompt_password() -> str:
    password = getpass("Admin password (min 12 chars): ")
    confirm = getpass("Confirm admin password: ")
    if password != confirm:
        raise DomainValidationError("Passwords do not match.")
    return password


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "create-admin":
        settings = get_settings()
        engine = build_engine(settings)
        session_factory = create_session_factory(engine)
        try:
            username = _prompt_username(args.username)
            password = _prompt_password()
            with session_factory() as db:
                admin = bootstrap_admin(
                    db,
                    username=username,
                    password=password,
                    full_name=args.full_name,
                )
            print(f"Initial ADMIN account '{admin.username}' created successfully (id={admin.id}).")
            return 0
        except (AdminBootstrapError, ConflictError, DomainValidationError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        finally:
            engine.dispose()

    if args.command == "dev-reset-admin":
        settings = get_settings()
        if settings.environment != "development":
            print(
                "Error: dev-reset-admin is permitted only when ENVIRONMENT=development.",
                file=sys.stderr,
            )
            return 1
        engine = build_engine(settings)
        session_factory = create_session_factory(engine)
        try:
            username = _prompt_username(args.username)
            password = _prompt_password()
            with session_factory() as db:
                admin = reset_dev_admin_password(
                    db,
                    settings=settings,
                    username=username,
                    password=password,
                )
            print(f"Development ADMIN '{admin.username}' unlocked and reset (id={admin.id}).")
            return 0
        except (AdminBootstrapError, DomainValidationError, ResourceNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        finally:
            engine.dispose()

    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
