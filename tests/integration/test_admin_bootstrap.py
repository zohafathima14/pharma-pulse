"""Integration tests for secure initial ADMIN bootstrap CLI."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.cli import AdminBootstrapError, bootstrap_admin, reset_dev_admin_password
from app.cli import main as cli_main
from app.core.config import get_settings
from app.core.security import verify_password
from app.db.session import create_sqlite_engine
from app.models import AuditEvent, User
from app.models.enums import UserRole
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker


def test_bootstrap_admin_succeeds_once_and_blocks_subsequent_attempts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI bootstraps initial ADMIN via getpass, hashes Argon2id, and refuses second admin."""
    db_file = tmp_path / "bootstrap_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    # CLI must never accept --password as a command-line argument
    with pytest.raises(SystemExit) as exc_info:
        cli_main(["create-admin", "--username", "rootadmin", "--password", "leak"])
    assert exc_info.value.code == 2

    # Interactive prompt via getpass succeeds on empty database
    passwords = iter(["SuperSecureAdmin!2026", "SuperSecureAdmin!2026"])
    monkeypatch.setattr("app.cli.getpass", lambda _prompt="": next(passwords))
    exit_code = cli_main(
        ["create-admin", "--username", "RootAdmin", "--full-name", "Primary Admin"]
    )
    assert exit_code == 0

    captured = capsys.readouterr()
    assert "SuperSecureAdmin!2026" not in captured.out
    assert "SuperSecureAdmin!2026" not in captured.err

    engine = create_sqlite_engine(db_url)
    try:
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        with session_factory() as db:
            admin = db.scalar(select(User).where(User.username == "rootadmin"))
            assert admin is not None
            assert admin.role == UserRole.ADMIN
            assert admin.is_active is True
            assert admin.password_hash.startswith("$argon2id$")
            assert verify_password("SuperSecureAdmin!2026", admin.password_hash) is True

            audit = db.scalar(select(AuditEvent).where(AuditEvent.action == "ADMIN_BOOTSTRAPPED"))
            assert audit is not None
            assert "SuperSecureAdmin" not in str(audit.after_json)

            # Second bootstrap attempt must fail while active ADMIN exists
            with pytest.raises(AdminBootstrapError, match="already exists"):
                bootstrap_admin(
                    db,
                    username="second_admin",
                    password="AnotherStrongPassword!2026",
                )
    finally:
        engine.dispose()
        get_settings.cache_clear()


def test_dev_reset_admin_unlocks_account_and_is_blocked_in_production(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """dev-reset-admin unlocks/resets ADMIN only in development and never leaks secrets."""
    db_file = tmp_path / "reset_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    engine = create_sqlite_engine(db_url)
    try:
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        with session_factory() as db:
            admin = bootstrap_admin(
                db,
                username="devadmin",
                password="InitialPassword!2026",
            )
            admin.failed_login_attempts = 5
            from datetime import UTC, datetime, timedelta

            admin.locked_until = datetime.now(UTC) + timedelta(minutes=15)
            db.commit()

        # Cannot pass --password via CLI flags
        with pytest.raises(SystemExit) as exc_info:
            cli_main(["dev-reset-admin", "--username", "devadmin", "--password", "leak"])
        assert exc_info.value.code == 2

        passwords = iter(["ResetDevAdmin!2026", "ResetDevAdmin!2026"])
        monkeypatch.setattr("app.cli.getpass", lambda _prompt="": next(passwords))
        exit_code = cli_main(["dev-reset-admin", "--username", "DevAdmin"])
        assert exit_code == 0

        captured = capsys.readouterr()
        assert "ResetDevAdmin!2026" not in captured.out
        assert "$argon2id$" not in captured.out

        with session_factory() as db:
            refreshed = db.scalar(select(User).where(User.username == "devadmin"))
            assert refreshed is not None
            assert refreshed.failed_login_attempts == 0
            assert refreshed.locked_until is None
            assert verify_password("ResetDevAdmin!2026", refreshed.password_hash) is True

            # Blocked when environment != development
            monkeypatch.setenv("ENVIRONMENT", "testing")
            get_settings.cache_clear()
            with pytest.raises(AdminBootstrapError, match="development"):
                reset_dev_admin_password(
                    db,
                    settings=get_settings(),
                    username="devadmin",
                    password="BlockedOutsideDev!2026",
                )
    finally:
        engine.dispose()
        get_settings.cache_clear()
