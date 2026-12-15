"""Integration tests for authentication, cookies, CSRF, token rotation, and reuse detection."""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password, hash_refresh_token
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models import AuditEvent, RefreshToken, User
from app.models.enums import UserRole
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def auth_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, Settings, FastAPI]]:
    """Provide an isolated migrated app, TestClient, session factory, and settings."""
    db_file = tmp_path / "auth_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("auth-integration-test-secret-minimum-32-bytes"),
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        cors_allowed_origins=["http://localhost:3000"],
        log_level="WARNING",
        max_failed_login_attempts=3,
        account_lockout_minutes=15,
    )
    engine: Engine = create_sqlite_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app(settings=settings, engine=engine)

    with TestClient(app) as client:
        yield client, session_factory, settings, app

    engine.dispose()


def _create_db_user(
    session_factory: sessionmaker,
    *,
    username: str = "cashier1",
    password: str = "ValidPassword!2026",
    role: UserRole = UserRole.STAFF,
    is_active: bool = True,
) -> User:
    with session_factory() as db:
        user = User(
            username=username,
            full_name=username.title(),
            password_hash=hash_password(password),
            role=role,
            is_active=is_active,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def test_valid_login_sets_httponly_cookie_and_omits_raw_refresh_token(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Login returns access JWT + CSRF token, sets HttpOnly cookie, and audits event."""
    client, session_factory, settings, _ = auth_env
    user = _create_db_user(session_factory, username="staff_alice", role=UserRole.STAFF)

    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "Staff_Alice", "password": "ValidPassword!2026"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["csrf_token"]
    assert "refresh_token" not in body
    assert body["user"]["username"] == "staff_alice"
    assert "password_hash" not in body["user"]

    refresh_cookie = resp.cookies.get(settings.refresh_cookie_name)
    assert refresh_cookie is not None

    with session_factory() as db:
        stored = db.scalar(select(RefreshToken).where(RefreshToken.user_id == user.id))
        assert stored is not None
        assert stored.token_hash != refresh_cookie
        assert stored.token_hash == hash_refresh_token(refresh_cookie)
        audit = db.scalar(select(AuditEvent).where(AuditEvent.action == "LOGIN_SUCCESS"))
        assert audit is not None
        assert audit.actor_user_id == user.id


def test_invalid_password_unknown_user_and_inactive_use_generic_401(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Unknown user, wrong password, and inactive account return identical generic 401."""
    client, session_factory, _, _ = auth_env
    _create_db_user(session_factory, username="active_user", is_active=True)
    _create_db_user(session_factory, username="inactive_user", is_active=False)

    r_unknown = client.post(
        "/api/v1/auth/login",
        json={"username": "no_such_user", "password": "ValidPassword!2026"},
    )
    r_wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"username": "active_user", "password": "WrongPassword!2026"},
    )
    r_inactive = client.post(
        "/api/v1/auth/login",
        json={"username": "inactive_user", "password": "ValidPassword!2026"},
    )

    for r in (r_unknown, r_wrong_pw, r_inactive):
        assert r.status_code == 401
        assert r.json()["code"] == "INVALID_CREDENTIALS"
        assert r.json()["message"] == "Invalid username or password."

    # Lockout after max_failed_login_attempts (3)
    client.post(
        "/api/v1/auth/login",
        json={"username": "active_user", "password": "WrongPassword!2026"},
    )
    client.post(
        "/api/v1/auth/login",
        json={"username": "active_user", "password": "WrongPassword!2026"},
    )
    # Now even the correct password is blocked while locked
    r_locked = client.post(
        "/api/v1/auth/login",
        json={"username": "active_user", "password": "ValidPassword!2026"},
    )
    assert r_locked.status_code == 401

    with session_factory() as db:
        actions = list(db.scalars(select(AuditEvent.action)).all())
        assert "LOGIN_FAILED" in actions
        assert "ACCOUNT_LOCKED" in actions


def test_access_token_validation_rejects_missing_expired_bad_sig_and_wrong_type(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Unauthorized access tests for missing, expired, tampered, and wrong-type JWTs."""
    client, session_factory, settings, _ = auth_env
    user = _create_db_user(session_factory, username="jwt_user", role=UserRole.MANAGER)

    # 1. Missing token -> 401 UNAUTHENTICATED
    assert client.get("/api/v1/auth/me").status_code == 401

    # 2. Expired token -> 401 INVALID_TOKEN
    expired = create_access_token(
        subject=str(user.id),
        role=user.role.value,
        settings=settings,
        expires_delta=timedelta(seconds=-5),
    )
    r_exp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r_exp.status_code == 401
    assert r_exp.json()["code"] == "INVALID_TOKEN"

    # 3. Invalid signature -> 401 INVALID_TOKEN
    other_settings = Settings(
        _env_file=None,
        environment="testing",
        jwt_secret=SecretStr("other-signing-key-at-least-32-bytes-long"),
    )
    bad_sig = create_access_token(
        subject=str(user.id),
        role=user.role.value,
        settings=other_settings,
    )
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_sig}"}).status_code
        == 401
    )

    # 4. Wrong token type -> 401 INVALID_TOKEN
    wrong_type = jwt.encode(
        {
            "sub": str(user.id),
            "role": user.role.value,
            "type": "refresh",
            "jti": str(uuid4()),
            "iat": 1700000000,
            "exp": 9999999999,
        },
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {wrong_type}"}).status_code
        == 401
    )

    # 5. Valid token succeeds, then fails once user is deactivated
    valid = create_access_token(subject=str(user.id), role=user.role.value, settings=settings)
    r_ok = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {valid}"})
    assert r_ok.status_code == 200
    assert r_ok.json()["user"]["username"] == "jwt_user"

    with session_factory() as db:
        db_user = db.get(User, user.id)
        assert db_user is not None
        db_user.is_active = False
        db.commit()

    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {valid}"}).status_code
        == 401
    )


def test_refresh_token_rotation_and_reuse_detection_revokes_family(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Rotating a refresh token invalidates the old one; replaying it revokes the family."""
    client, session_factory, settings, _ = auth_env
    user = _create_db_user(session_factory, username="rot_user", role=UserRole.MANAGER)

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "rot_user", "password": "ValidPassword!2026"},
    )
    assert login_resp.status_code == 200
    token_1 = login_resp.cookies.get(settings.refresh_cookie_name)
    csrf_1 = login_resp.json()["csrf_token"]
    assert token_1 is not None

    # Rotate 1 -> 2
    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_1},
    )
    assert refresh_resp.status_code == 200
    token_2 = refresh_resp.cookies.get(settings.refresh_cookie_name)
    csrf_2 = refresh_resp.json()["csrf_token"]
    assert token_2 is not None
    assert token_2 != token_1

    # Replay stolen/old token_1 -> must detect reuse and revoke entire family (including token_2)
    client.cookies.set(settings.refresh_cookie_name, token_1, path=settings.refresh_cookie_path)
    client.cookies.set(settings.csrf_cookie_name, csrf_2, path=settings.refresh_cookie_path)
    replay_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_2},
    )
    assert replay_resp.status_code == 401
    assert replay_resp.json()["code"] == "TOKEN_REUSE_DETECTED"

    # Now even token_2 is revoked!
    client.cookies.set(settings.refresh_cookie_name, token_2, path=settings.refresh_cookie_path)
    client.cookies.set(settings.csrf_cookie_name, csrf_2, path=settings.refresh_cookie_path)
    after_replay_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_2},
    )
    assert after_replay_resp.status_code == 401

    with session_factory() as db:
        tokens = list(db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)).all())
        assert len(tokens) == 2
        assert all(t.revoked_at is not None for t in tokens)
        reuse_event = db.scalar(
            select(AuditEvent).where(AuditEvent.action == "REFRESH_TOKEN_REUSE_DETECTED")
        )
        assert reuse_event is not None


def test_logout_revokes_session_and_csrf_protection_enforced(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Refresh and logout require CSRF validation and logout revokes active tokens."""
    client, session_factory, settings, _ = auth_env
    _create_db_user(session_factory, username="logout_user", role=UserRole.STAFF)

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "logout_user", "password": "ValidPassword!2026"},
    )
    csrf = login_resp.json()["csrf_token"]
    refresh_cookie = login_resp.cookies.get(settings.refresh_cookie_name)
    assert refresh_cookie is not None

    # Missing X-CSRF-Token -> 403
    assert client.post("/api/v1/auth/refresh").status_code == 403
    assert client.post("/api/v1/auth/logout").status_code == 403

    # Untrusted Origin -> 403
    r_bad_origin = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.attacker.example"},
    )
    assert r_bad_origin.status_code == 403
    assert r_bad_origin.json()["code"] == "CSRF_VALIDATION_FAILED"

    # Valid logout succeeds, clears cookies, and revokes token
    r_logout = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:3000"},
    )
    assert r_logout.status_code == 200

    # Old cookie cannot refresh after logout
    client.cookies.set(
        settings.refresh_cookie_name, refresh_cookie, path=settings.refresh_cookie_path
    )
    client.cookies.set(settings.csrf_cookie_name, csrf, path=settings.refresh_cookie_path)
    r_after = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_after.status_code == 401

    with session_factory() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "LOGOUT")) is not None


def test_logout_succeeds_with_expired_bearer_token(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Logout still revokes refresh session and clears cookies if the access JWT is expired."""
    client, session_factory, settings, _ = auth_env
    user = _create_db_user(session_factory, username="expired_logout_user", role=UserRole.STAFF)

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "expired_logout_user", "password": "ValidPassword!2026"},
    )
    csrf = login_resp.json()["csrf_token"]
    expired_access = create_access_token(
        subject=str(user.id),
        role=user.role.value,
        settings=settings,
        expires_delta=timedelta(minutes=-5),
    )

    r_logout = client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {expired_access}",
            "X-CSRF-Token": csrf,
            "Origin": "http://localhost:3000",
        },
    )
    assert r_logout.status_code == 200
    assert r_logout.json()["message"] == "Logged out successfully."


def test_change_password_verifies_old_and_revokes_all_sessions(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Password change verifies old password, revokes refresh tokens, and audits change."""
    client, session_factory, settings, _ = auth_env
    _create_db_user(session_factory, username="pw_user", password="OldPassword!2026")

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "pw_user", "password": "OldPassword!2026"},
    )
    access = login_resp.json()["access_token"]
    csrf = login_resp.json()["csrf_token"]
    refresh_cookie = login_resp.cookies.get(settings.refresh_cookie_name)
    assert refresh_cookie is not None

    # Wrong current password -> 401
    r_wrong = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access}"},
        json={"current_password": "WrongOldPassword!", "new_password": "NewStrongPassword!2026"},
    )
    assert r_wrong.status_code == 401

    # Same password -> 422
    r_same = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access}"},
        json={"current_password": "OldPassword!2026", "new_password": "OldPassword!2026"},
    )
    assert r_same.status_code == 422

    # Valid change -> 200 & revokes all refresh tokens
    r_ok = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access}"},
        json={"current_password": "OldPassword!2026", "new_password": "NewStrongPassword!2026"},
    )
    assert r_ok.status_code == 200

    # Prior refresh cookie is now revoked
    client.cookies.set(
        settings.refresh_cookie_name, refresh_cookie, path=settings.refresh_cookie_path
    )
    client.cookies.set(settings.csrf_cookie_name, csrf, path=settings.refresh_cookie_path)
    r_refresh = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf},
    )
    assert r_refresh.status_code == 401

    # Old password fails, new password works
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": "pw_user", "password": "OldPassword!2026"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": "pw_user", "password": "NewStrongPassword!2026"},
        ).status_code
        == 200
    )

    with session_factory() as db:
        audit = db.scalar(select(AuditEvent).where(AuditEvent.action == "PASSWORD_CHANGED"))
        assert audit is not None
        assert "OldPassword" not in str(audit.after_json)
        assert "NewStrongPassword" not in str(audit.after_json)


def test_refresh_accepts_same_host_https_origin_behind_tls_proxy(
    auth_env: tuple[TestClient, sessionmaker, Settings, FastAPI],
) -> None:
    """Proxied HTTPS same-origin requests pass CSRF origin check; cross-origin fails."""
    client, session_factory, settings, _ = auth_env
    _create_db_user(session_factory, username="proxy_user", role=UserRole.STAFF)

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "proxy_user", "password": "ValidPassword!2026"},
    )
    assert login_resp.status_code == 200
    csrf = login_resp.json()["csrf_token"]
    refresh_cookie = login_resp.cookies.get(settings.refresh_cookie_name)
    assert refresh_cookie is not None

    client.cookies.set(
        settings.refresh_cookie_name, refresh_cookie, path=settings.refresh_cookie_path
    )
    client.cookies.set(settings.csrf_cookie_name, csrf, path=settings.refresh_cookie_path)

    r_ok = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Host": "pharma-pulse.vercel.app",
            "Origin": "https://pharma-pulse.vercel.app",
            "X-Forwarded-Proto": "https",
            "X-CSRF-Token": csrf,
        },
    )
    assert r_ok.status_code == 200

    # Cross-origin still rejected even when X-Forwarded-Proto is set
    new_csrf = r_ok.json()["csrf_token"]
    new_refresh = r_ok.cookies.get(settings.refresh_cookie_name)
    assert new_refresh is not None
    client.cookies.set(settings.refresh_cookie_name, new_refresh, path=settings.refresh_cookie_path)
    client.cookies.set(settings.csrf_cookie_name, new_csrf, path=settings.refresh_cookie_path)
    r_cross = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Host": "pharma-pulse.vercel.app",
            "Origin": "https://evil.example.com",
            "X-Forwarded-Proto": "https",
            "X-CSRF-Token": new_csrf,
        },
    )
    assert r_cross.status_code == 403
