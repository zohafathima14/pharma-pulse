"""Integration tests for Supplier management API, GSTIN validation, search, and RBAC."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError, PermissionDeniedError
from app.core.permissions import ActorContext, permissions_for_role
from app.core.security import hash_password
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models import AuditEvent, Purchase, User
from app.models.enums import PurchaseStatus, UserRole
from app.schemas.supplier import SupplierCreate
from app.services.supplier_service import SupplierService
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def sup_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, dict[UserRole, str]]]:
    """Provide isolated migrated app with one user per role and JWT tokens."""
    db_file = tmp_path / "sup_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("sup-integration-test-secret-minimum-32-bytes"),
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


def test_supplier_crud_gstin_search_filter_pagination_and_audit(
    sup_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """Create, GSTIN validation, search by name/contact, filter, paginate, update, status."""
    client, session_factory, tokens = sup_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}

    # 1. Invalid GSTIN rejected with 422
    r_bad_gstin = client.post(
        "/api/v1/suppliers",
        headers=mgr_hdr,
        json={"name": "Bad Tax Vendor", "gstin": "NOT_A_GSTIN"},
    )
    assert r_bad_gstin.status_code == 422

    # 2. Create suppliers
    r1 = client.post(
        "/api/v1/suppliers",
        headers=mgr_hdr,
        json={
            "name": "Apex Pharma Distributors",
            "contact_person": "Suresh Menon",
            "phone": "+91-9811112222",
            "email": "Orders@ApexPharma.example",
            "address": "Mumbai",
            "gstin": "27aaacb1234c1z5",
        },
    )
    assert r1.status_code == 201
    assert r1.json()["gstin"] == "27AAACB1234C1Z5"
    assert r1.json()["email"] == "orders@apexpharma.example"
    sup_id = r1.json()["id"]

    r2 = client.post(
        "/api/v1/suppliers",
        headers=mgr_hdr,
        json={
            "name": "Beta Medicos",
            "contact_person": "Neha Verma",
            "phone": "+91-9900001111",
            "email": "sales@betamed.example",
            "is_active": False,
        },
    )
    assert r2.status_code == 201

    # 3. Search by supplier name and contact details (phone / contact_person / email)
    assert client.get("/api/v1/suppliers?search=apex", headers=mgr_hdr).json()["total"] == 1
    assert client.get("/api/v1/suppliers?search=neha%20verma", headers=mgr_hdr).json()["total"] == 1
    assert client.get("/api/v1/suppliers?search=9811112222", headers=mgr_hdr).json()["total"] == 1

    # 4. Active/inactive filtering + pagination
    r_inactive = client.get("/api/v1/suppliers?is_active=false", headers=mgr_hdr)
    assert r_inactive.status_code == 200
    assert r_inactive.json()["total"] == 1
    assert r_inactive.json()["items"][0]["name"] == "Beta Medicos"

    r_page = client.get("/api/v1/suppliers?page=1&page_size=1", headers=mgr_hdr)
    assert r_page.json()["total"] == 2
    assert r_page.json()["total_pages"] == 2

    # 5. Detail + PATCH + Status toggle
    assert client.get(f"/api/v1/suppliers/{sup_id}", headers=mgr_hdr).status_code == 200
    r_patch = client.patch(
        f"/api/v1/suppliers/{sup_id}",
        headers=mgr_hdr,
        json={"phone": "+91-9811119999"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["phone"] == "+91-9811119999"

    r_deact = client.patch(
        f"/api/v1/suppliers/{sup_id}/status",
        headers=mgr_hdr,
        json={"is_active": False, "reason": "Contract paused"},
    )
    assert r_deact.status_code == 200
    assert r_deact.json()["is_active"] is False

    r_act = client.patch(
        f"/api/v1/suppliers/{sup_id}/status",
        headers=mgr_hdr,
        json={"is_active": True, "reason": "Contract resumed"},
    )
    assert r_act.status_code == 200
    assert r_act.json()["is_active"] is True

    with session_factory() as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
        assert {
            "SUPPLIER_CREATED",
            "SUPPLIER_UPDATED",
            "SUPPLIER_DEACTIVATED",
            "SUPPLIER_ACTIVATED",
        }.issubset(actions)


def test_supplier_rbac_and_purchase_history_delete_protection(
    sup_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """STAFF/AUDITOR are read-only; suppliers with purchases cannot be deleted."""
    client, session_factory, tokens = sup_env

    r_create = client.post(
        "/api/v1/suppliers",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={"name": "History Protected Supplier"},
    )
    assert r_create.status_code == 201
    sup_id = r_create.json()["id"]

    for readonly_role in (UserRole.STAFF, UserRole.AUDITOR):
        hdr = {"Authorization": f"Bearer {tokens[readonly_role]}"}
        assert client.get("/api/v1/suppliers", headers=hdr).status_code == 200
        assert client.get(f"/api/v1/suppliers/{sup_id}", headers=hdr).status_code == 200
        assert (
            client.post(
                "/api/v1/suppliers",
                headers=hdr,
                json={"name": "Denied Supplier"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/suppliers/{sup_id}",
                headers=hdr,
                json={"name": "Tampered"},
            ).status_code
            == 403
        )

    assert (
        client.delete(
            f"/api/v1/suppliers/{sup_id}",
            headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        ).status_code
        == 405
    )

    with session_factory() as db:
        auditor_actor = ActorContext(
            user_id=db.query(User).filter_by(username="auditor").one().id,
            username="auditor",
            role=UserRole.AUDITOR,
            permissions=permissions_for_role(UserRole.AUDITOR),
            request_id="req_svc_sup",
        )
        with pytest.raises(PermissionDeniedError):
            SupplierService(db).create_supplier(
                auditor_actor,
                SupplierCreate(name="Auditor Blocked"),
            )

        admin_id = db.query(User).filter_by(username="admin").one().id
        admin_actor = ActorContext(
            user_id=admin_id,
            username="admin",
            role=UserRole.ADMIN,
            permissions=permissions_for_role(UserRole.ADMIN),
            request_id="req_del_sup",
        )
        db.add(
            Purchase(
                purchase_reference="PUR-HIST-001",
                supplier_id=UUID(sup_id),
                supplier_snapshot={"name": "History Protected Supplier"},
                purchase_date=date(2026, 12, 13),
                invoice_reference="INV-HIST-1",
                status=PurchaseStatus.RECEIVED,
                subtotal=Decimal("100.0000"),
                total_amount=Decimal("100.0000"),
                created_by=admin_id,
            )
        )
        db.commit()

        with pytest.raises(ConflictError, match="Cannot delete supplier"):
            SupplierService(db).delete_supplier(admin_actor, UUID(sup_id))
