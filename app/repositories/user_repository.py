"""Repository for User and RefreshToken persistence queries."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import RefreshToken, User


class UserRepository:
    """Encapsulates SQLAlchemy queries for users and refresh tokens."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: UUID) -> User | None:
        """Fetch a user by primary key."""
        return self.db.get(User, user_id)

    def get_by_username(self, username: str) -> User | None:
        """Fetch a user by normalized lowercase username."""
        stmt = select(User).where(User.username == username.strip().lower())
        return self.db.scalar(stmt)

    def list_users(self, *, page: int, page_size: int) -> tuple[list[User], int]:
        """Return paginated users ordered by creation date and username."""
        total = self.db.scalar(select(func.count()).select_from(User)) or 0
        offset = (page - 1) * page_size
        stmt = (
            select(User)
            .order_by(User.created_at.desc(), User.username.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(self.db.scalars(stmt).all())
        return items, int(total)

    def count_active_admins(self) -> int:
        """Count currently active ADMIN users (used to protect the last admin)."""
        stmt = (
            select(func.count())
            .select_from(User)
            .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
        )
        return int(self.db.scalar(stmt) or 0)

    def add_user(self, user: User) -> User:
        """Stage a new User instance in the current session."""
        self.db.add(user)
        self.db.flush()
        return user

    def get_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Lookup a stored refresh token by its SHA-256 digest."""
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        return self.db.scalar(stmt)

    def add_refresh_token(self, token: RefreshToken) -> RefreshToken:
        """Stage a new hashed refresh token."""
        self.db.add(token)
        self.db.flush()
        return token

    def revoke_token_family(self, family_id: UUID, *, revoked_at: datetime | None = None) -> int:
        """Revoke every active token belonging to the specified token family."""
        ts = revoked_at or datetime.now(UTC)
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=ts)
        )
        result = self.db.execute(stmt)
        return int(result.rowcount or 0)

    def revoke_all_for_user(self, user_id: UUID, *, revoked_at: datetime | None = None) -> int:
        """Revoke all active refresh tokens belonging to a user."""
        ts = revoked_at or datetime.now(UTC)
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=ts)
        )
        result = self.db.execute(stmt)
        return int(result.rowcount or 0)
