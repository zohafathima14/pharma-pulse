"""Integration tests for RBAC, service-layer enforcement, user management, and audits."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.exceptions import PermissionDeniedError
from app.core.permissions import (
    ActorContext,
    Permission,
    permissions_for_role,
    project_batch_for_actor,
    require_permission,
)
from app.core.security import hash_password
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models import AuditEvent, Batch, Medicine, User
from app.models.enums import UserRole
from app.schemas.batch import BatchRead, BatchReadPublic
from app.schemas.user import UserCreate, UserUpdate
from app.services.user_service import UserService
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def rbac_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, dict[UserRole, str]]]:
    """Bootstrap isolated DB with one user per role and return bearer tokens."""
    db_file = tmp_path / "rbac_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("rbac-integration-test-secret-minimum-32-bytes"),
        cors_allowed_origins=["http://localhost:3000"],
        log_level="WARNING",
    )
    engine = create_sqlite_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app(settings=settings, engine=engine)

    with session_factory() as db:
        for role in (UserRole.ADMIN, UserRole.MANAGER, UserRole.STAFF, UserRole.AUDITOR):
            db.add(
                User(
                    username=role.value.lower(),
                    full_name=f"{role.value} User",
                    password_hash=hash_password("RolePassword!2026"),
                    role=role,
                    is_active=True,
                )
            )
        db.commit()

    tokens: dict[UserRole, str] = {}
    with TestClient(app) as client:
        for role in (UserRole.ADMIN, UserRole.MANAGER, UserRole.STAFF, UserRole.AUDITOR):
            resp = client.post(
                "/api/v1/auth/login",
                json={"username": role.value.lower(), "password": "RolePassword!2026"},
            )
            assert resp.status_code == 200
            tokens[role] = resp.json()["access_token"]
        yield client, session_factory, tokens

    engine.dispose()


def test_role_based_endpoint_access_and_service_layer_enforcement(
    rbac_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """Only ADMIN can manage users via API and directly in UserService."""
    client, session_factory, tokens = rbac_env

    # Unauthenticated -> 401 (not 403)
    assert client.get("/api/v1/users").status_code == 401

    # MANAGER, STAFF, AUDITOR -> 403 FORBIDDEN on user management
    for non_admin in (UserRole.MANAGER, UserRole.STAFF, UserRole.AUDITOR):
        r_list = client.get(
            "/api/v1/users",
            headers={"Authorization": f"Bearer {tokens[non_admin]}"},
        )
        assert r_list.status_code == 403
        assert r_list.json()["code"] == "PERMISSION_DENIED"

        r_create = client.post(
            "/api/v1/users",
            headers={"Authorization": f"Bearer {tokens[non_admin]}"},
            json={
                "username": f"blocked_{non_admin.value.lower()}",
                "full_name": "Blocked",
                "password": "ValidPassword!2026",
                "role": "STAFF",
            },
        )
        assert r_create.status_code == 403

    # Direct service-layer enforcement (independent of API route guards)
    with session_factory() as db:
        manager_actor = ActorContext(
            user_id=db.query(User).filter_by(username="manager").one().id,
            username="manager",
            role=UserRole.MANAGER,
            permissions=permissions_for_role(UserRole.MANAGER),
            request_id="req_service_test",
        )
        with pytest.raises(PermissionDeniedError):
            UserService(db).create_user(
                manager_actor,
                UserCreate(
                    username="direct_bypass_attempt",
                    full_name="Bypass",
                    password="ValidPassword!2026",
                    role=UserRole.ADMIN,
                ),
            )


def test_admin_user_lifecycle_last_admin_and_self_protection(
    rbac_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """ADMIN creates/updates users, protects last ADMIN, and blocks self-role-escalation."""
    client, session_factory, tokens = rbac_env
    admin_hdr = {"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"}

    with session_factory() as db:
        admin_id = db.query(User).filter_by(username="admin").one().id
        staff_id = db.query(User).filter_by(username="staff").one().id

    # Cannot demote or deactivate the last active ADMIN
    r_demote_last = client.patch(
        f"/api/v1/users/{admin_id}",
        headers=admin_hdr,
        json={"role": "MANAGER"},
    )
    assert r_demote_last.status_code == 403  # self-role-change blocked first

    # Create a second ADMIN, verify self-deactivation is blocked, then demote second ADMIN
    r_create_admin2 = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "username": "admin2",
            "full_name": "Second Admin",
            "password": "StrongAdminPass!2026",
            "role": "ADMIN",
        },
    )
    assert r_create_admin2.status_code == 201
    admin2_id = r_create_admin2.json()["id"]
    assert "password_hash" not in r_create_admin2.json()

    # Now admin2 CAN be demoted because admin1 remains active
    r_demote_admin2 = client.patch(
        f"/api/v1/users/{admin2_id}",
        headers=admin_hdr,
        json={"role": "MANAGER"},
    )
    assert r_demote_admin2.status_code == 200
    assert r_demote_admin2.json()["role"] == "MANAGER"

    # Now only 1 active ADMIN remains: another ADMIN actor calling UserService cannot deactivate
    with session_factory() as db:
        hypothetical_admin = ActorContext(
            user_id=staff_id,  # different actor ID to hit last-admin check rather than self check
            username="external_admin",
            role=UserRole.ADMIN,
            permissions=permissions_for_role(UserRole.ADMIN),
            request_id="req_last_admin",
        )
        from app.core.exceptions import ConflictError

        with pytest.raises(ConflictError, match="last active ADMIN"):
            UserService(db).update_user(hypothetical_admin, admin_id, UserUpdate(is_active=False))

    # Admin can deactivate staff and revoke sessions; deactivated staff loses JWT access
    r_deact = client.patch(
        f"/api/v1/users/{staff_id}",
        headers=admin_hdr,
        json={"is_active": False},
    )
    assert r_deact.status_code == 200
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        ).status_code
        == 401
    )

    # Admin can administratively revoke sessions
    r_revoke = client.post(
        f"/api/v1/users/{admin2_id}/revoke-sessions",
        headers=admin_hdr,
    )
    assert r_revoke.status_code == 200


def test_staff_purchase_cost_restriction_and_auditor_readonly_restrictions(
    rbac_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """STAFF hides purchase_cost; AUDITOR has read-only access and zero write permissions."""
    client, session_factory, _ = rbac_env

    with session_factory() as db:
        med = Medicine(
            medicine_code="MED-COST-CHECK",
            name="Test Med",
            unit_of_measurement="strip",
            reorder_level=Decimal("5.000"),
        )
        db.add(med)
        db.flush()
        batch = Batch(
            medicine_id=med.id,
            batch_number="B-COST-1",
            expiry_date=date(2027, 12, 31),
            received_date=date(2026, 12, 13),
            sellable_quantity=Decimal("10.000"),
            purchase_cost_reference=Decimal("45.5000"),
            selling_price=Decimal("70.0000"),
        )
        db.add(batch)
        db.commit()

        staff_actor = ActorContext(
            user_id=db.query(User).filter_by(username="staff").one().id,
            username="staff",
            role=UserRole.STAFF,
            permissions=permissions_for_role(UserRole.STAFF),
            request_id="req_cost_staff",
        )
        auditor_actor = ActorContext(
            user_id=db.query(User).filter_by(username="auditor").one().id,
            username="auditor",
            role=UserRole.AUDITOR,
            permissions=permissions_for_role(UserRole.AUDITOR),
            request_id="req_cost_auditor",
        )

        staff_view = project_batch_for_actor(batch, staff_actor)
        assert isinstance(staff_view, BatchReadPublic)
        assert "purchase_cost_reference" not in staff_view.model_dump()

        auditor_view = project_batch_for_actor(batch, auditor_actor)
        assert isinstance(auditor_view, BatchRead)
        assert auditor_view.purchase_cost_reference == Decimal("45.5000")

        # AUDITOR has zero write permissions
        for write_perm in (
            Permission.MEDICINES_WRITE,
            Permission.SUPPLIERS_WRITE,
            Permission.PURCHASES_WRITE,
            Permission.BATCHES_BLOCK,
            Permission.STOCK_ADJUST,
            Permission.SALES_CREATE,
            Permission.RETURNS_CREATE,
            Permission.RETURNS_APPROVE,
            Permission.USERS_MANAGE,
            Permission.SETTINGS_MANAGE,
        ):
            with pytest.raises(PermissionDeniedError):
                require_permission(auditor_actor, write_perm)


def test_audit_visibility_matrix_across_roles(
    rbac_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """ADMIN and AUDITOR see full audits; MANAGER sees operational only; STAFF gets 403."""
    client, session_factory, tokens = rbac_env

    # Create a user (triggers USER_CREATED) and insert an operational audit event
    client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "username": "audited_staff",
            "full_name": "Audited Staff",
            "password": "ValidPassword!2026",
            "role": "STAFF",
        },
    )
    with session_factory() as db:
        manager_id = db.query(User).filter_by(username="manager").one().id
        db.add(
            AuditEvent(
                actor_user_id=manager_id,
                actor_role="MANAGER",
                action="STOCK_ADJUSTMENT",
                entity_type="batch",
                entity_id="batch-1",
                reason="Damaged strip",
                request_id="req_op_audit",
            )
        )
        db.commit()

    # STAFF -> 403
    assert (
        client.get(
            "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        ).status_code
        == 403
    )

    # ADMIN & AUDITOR -> full visibility (LOGIN_SUCCESS + USER_CREATED + STOCK_ADJUSTMENT)
    for full_role in (UserRole.ADMIN, UserRole.AUDITOR):
        r_full = client.get(
            "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {tokens[full_role]}"},
        )
        assert r_full.status_code == 200
        actions = {item["action"] for item in r_full.json()["items"]}
        assert {"LOGIN_SUCCESS", "USER_CREATED", "STOCK_ADJUSTMENT"}.issubset(actions)

    # MANAGER -> operational audit visibility only (sees STOCK_ADJUSTMENT, not USER_CREATED)
    r_mgr = client.get(
        "/api/v1/audit-events",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
    )
    assert r_mgr.status_code == 200
    mgr_actions = {item["action"] for item in r_mgr.json()["items"]}
    assert "STOCK_ADJUSTMENT" in mgr_actions
    assert "USER_CREATED" not in mgr_actions
    assert "LOGIN_SUCCESS" not in mgr_actions
