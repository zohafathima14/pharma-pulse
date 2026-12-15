"""Integration tests for Medicine management API, RBAC, search, and audit logging."""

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
from app.models import AuditEvent, Batch, User
from app.models.enums import UserRole
from app.schemas.medicine import MedicineCreate
from app.services.medicine_service import MedicineService
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def med_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, dict[UserRole, str]]]:
    """Provide isolated migrated app with one user per role and JWT tokens."""
    db_file = tmp_path / "med_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("med-integration-test-secret-minimum-32-bytes"),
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


def test_medicine_crud_search_filter_sort_pagination_and_audit(
    med_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """Create, duplicate check, search, filter, sort, paginate, update, and toggle status."""
    client, session_factory, tokens = med_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}

    # 1. Create three medicines
    payloads = [
        {
            "medicine_code": "MED-101",
            "name": "Dolo 650",
            "generic_name": "Paracetamol",
            "brand": "Dolo",
            "manufacturer": "Micro Labs",
            "category": "Analgesic",
            "dosage_form": "Tablet",
            "strength": "650mg",
            "unit_of_measurement": "strip",
            "barcode": "890100000101",
            "reorder_level": "15.000",
        },
        {
            "medicine_code": "MED-102",
            "name": "Augmentin 625 Duo",
            "generic_name": "Amoxicillin + Clavulanic Acid",
            "brand": "Augmentin",
            "manufacturer": "GSK",
            "category": "Antibiotic",
            "dosage_form": "Tablet",
            "strength": "625mg",
            "unit_of_measurement": "strip",
            "reorder_level": "10.000",
        },
        {
            "medicine_code": "MED-103",
            "name": "Calpol 500",
            "generic_name": "Paracetamol",
            "brand": "Calpol",
            "manufacturer": "GSK",
            "category": "Analgesic",
            "dosage_form": "Tablet",
            "strength": "500mg",
            "unit_of_measurement": "strip",
            "reorder_level": "20.000",
            "is_active": False,
        },
    ]
    created_ids: list[str] = []
    for item in payloads:
        r = client.post("/api/v1/medicines", headers=mgr_hdr, json=item)
        assert r.status_code == 201
        created_ids.append(r.json()["id"])

    # 2. Duplicate medicine_code (even different case) rejected with 409
    r_dup = client.post(
        "/api/v1/medicines",
        headers=mgr_hdr,
        json={
            "medicine_code": "med-101",
            "name": "Another Paracetamol",
            "unit_of_measurement": "strip",
        },
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["code"] == "DUPLICATE_MEDICINE_CODE"

    # 3. Search by generic_name & name
    r_search = client.get(
        "/api/v1/medicines?search=paracetamol&sort_by=reorder_level&sort_dir=desc",
        headers=mgr_hdr,
    )
    assert r_search.status_code == 200
    assert r_search.json()["total"] == 2
    assert [m["medicine_code"] for m in r_search.json()["items"]] == ["MED-103", "MED-101"]

    # 4. Filter by manufacturer, category, and is_active
    r_filter = client.get(
        "/api/v1/medicines?manufacturer=gsk&category=Analgesic&is_active=false",
        headers=mgr_hdr,
    )
    assert r_filter.status_code == 200
    assert r_filter.json()["total"] == 1
    assert r_filter.json()["items"][0]["medicine_code"] == "MED-103"

    # 5. Pagination
    r_page1 = client.get(
        "/api/v1/medicines?page=1&page_size=2&sort_by=medicine_code&sort_dir=asc",
        headers=mgr_hdr,
    )
    assert r_page1.status_code == 200
    assert r_page1.json()["total"] == 3
    assert r_page1.json()["total_pages"] == 2
    assert len(r_page1.json()["items"]) == 2

    # 6. Get detail + PATCH update + PATCH status
    med_id = created_ids[0]
    assert client.get(f"/api/v1/medicines/{med_id}", headers=mgr_hdr).status_code == 200

    r_patch = client.patch(
        f"/api/v1/medicines/{med_id}",
        headers=mgr_hdr,
        json={"reorder_level": "25.000", "brand": "Dolo Forte"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["reorder_level"] == "25.000"
    assert r_patch.json()["brand"] == "Dolo Forte"

    r_deact = client.patch(
        f"/api/v1/medicines/{med_id}/status",
        headers=mgr_hdr,
        json={"is_active": False, "reason": "Discontinued pack size"},
    )
    assert r_deact.status_code == 200
    assert r_deact.json()["is_active"] is False

    r_react = client.patch(
        f"/api/v1/medicines/{med_id}/status",
        headers=mgr_hdr,
        json={"is_active": True, "reason": "Re-enabled"},
    )
    assert r_react.status_code == 200
    assert r_react.json()["is_active"] is True

    # 7. Audit events generated cleanly
    with session_factory() as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
        assert {
            "MEDICINE_CREATED",
            "MEDICINE_UPDATED",
            "MEDICINE_DEACTIVATED",
            "MEDICINE_ACTIVATED",
        }.issubset(actions)


def test_medicine_rbac_and_referenced_deletion_protection(
    med_env: tuple[TestClient, sessionmaker, dict[UserRole, str]],
) -> None:
    """All 4 roles respect RBAC; referenced medicines cannot be deleted."""
    client, session_factory, tokens = med_env

    # Unauthenticated -> 401
    assert client.get("/api/v1/medicines").status_code == 401

    # ADMIN creates medicine
    r_create = client.post(
        "/api/v1/medicines",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "medicine_code": "MED-RBAC",
            "name": "Cetirizine 10mg",
            "unit_of_measurement": "strip",
        },
    )
    assert r_create.status_code == 201
    med_id = r_create.json()["id"]

    # STAFF & AUDITOR: read allowed (200), write denied (403)
    for readonly_role in (UserRole.STAFF, UserRole.AUDITOR):
        hdr = {"Authorization": f"Bearer {tokens[readonly_role]}"}
        assert client.get("/api/v1/medicines", headers=hdr).status_code == 200
        assert client.get(f"/api/v1/medicines/{med_id}", headers=hdr).status_code == 200
        assert (
            client.post(
                "/api/v1/medicines",
                headers=hdr,
                json={
                    "medicine_code": "MED-FORBIDDEN",
                    "name": "Blocked",
                    "unit_of_measurement": "strip",
                },
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/medicines/{med_id}",
                headers=hdr,
                json={"name": "Tampered"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/medicines/{med_id}/status",
                headers=hdr,
                json={"is_active": False},
            ).status_code
            == 403
        )

    # No DELETE HTTP endpoint exposed (prefers deactivation)
    assert (
        client.delete(
            f"/api/v1/medicines/{med_id}",
            headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        ).status_code
        == 405
    )

    # Service-layer RBAC + deletion guard when referenced by batch
    with session_factory() as db:
        staff_actor = ActorContext(
            user_id=db.query(User).filter_by(username="staff").one().id,
            username="staff",
            role=UserRole.STAFF,
            permissions=permissions_for_role(UserRole.STAFF),
            request_id="req_svc_med",
        )
        with pytest.raises(PermissionDeniedError):
            MedicineService(db).create_medicine(
                staff_actor,
                MedicineCreate(
                    medicine_code="MED-SVC-DENIED",
                    name="Denied",
                    unit_of_measurement="strip",
                ),
            )

        admin_actor = ActorContext(
            user_id=db.query(User).filter_by(username="admin").one().id,
            username="admin",
            role=UserRole.ADMIN,
            permissions=permissions_for_role(UserRole.ADMIN),
            request_id="req_del_med",
        )
        db.add(
            Batch(
                medicine_id=UUID(med_id),
                batch_number="B-REF-01",
                expiry_date=date(2027, 12, 31),
                received_date=date(2026, 12, 13),
                sellable_quantity=Decimal("10.000"),
            )
        )
        db.commit()

        with pytest.raises(ConflictError, match="Cannot delete medicine"):
            MedicineService(db).delete_medicine(admin_actor, UUID(med_id))
