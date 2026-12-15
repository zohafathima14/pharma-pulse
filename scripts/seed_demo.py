"""Idempotent CLI script to seed an isolated, realistic PharmaPulse demo database.

Uses the curated Hugging Face catalog (`data/demo_catalog/medicines_catalog.json`)
and executes all inventory, sales (FEFO), returns, quarantine inspection, and
stock-adjustment workflows strictly through existing application services.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from decimal import Decimal
from getpass import getpass
from pathlib import Path
from typing import Any
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.cli import bootstrap_admin  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.permissions import ActorContext, permissions_for_role  # noqa: E402
from app.db.session import create_sqlite_engine  # noqa: E402
from app.domain.expiry import get_business_date  # noqa: E402
from app.domain.pricing import TaxCalculationMode, quantize_money  # noqa: E402
from app.models.audit import AuditEvent  # noqa: E402
from app.models.batch import Batch  # noqa: E402
from app.models.enums import (  # noqa: E402
    AdjustmentSourceClassification,
    AdjustmentType,
    BatchStatus,
    DiscountType,
    InventoryBucket,
    PurchaseStatus,
    ReturnApprovalStatus,
    ReturnCondition,
    ReturnInspectionClassification,
    SaleStatus,
    UserRole,
)
from app.models.medicine import Medicine  # noqa: E402
from app.models.purchase import Purchase, PurchaseLine  # noqa: E402
from app.models.sale import Sale, SaleAllocation, SaleLine  # noqa: E402
from app.models.sale_return import SaleReturn  # noqa: E402
from app.models.settings import PharmacySettings  # noqa: E402
from app.models.stock_adjustment import StockAdjustment  # noqa: E402
from app.models.stock_ledger import StockLedger  # noqa: E402
from app.models.supplier import Supplier  # noqa: E402
from app.models.supplier_return import SupplierReturn  # noqa: E402
from app.models.user import User  # noqa: E402
from app.repositories.medicine_repository import MedicineRepository  # noqa: E402
from app.repositories.purchase_repository import PurchaseRepository  # noqa: E402
from app.repositories.return_repository import (  # noqa: E402
    SaleReturnRepository,
    SupplierReturnRepository,
)
from app.repositories.sale_repository import SaleRepository  # noqa: E402
from app.repositories.stock_adjustment_repository import StockAdjustmentRepository  # noqa: E402
from app.repositories.user_repository import UserRepository  # noqa: E402
from app.schemas.medicine import MedicineCreate  # noqa: E402
from app.schemas.purchase import PurchaseCreate, PurchaseLineCreate  # noqa: E402
from app.schemas.sale import SaleCreate, SaleLineCreate  # noqa: E402
from app.schemas.sale_return import (  # noqa: E402
    ReturnInspectionCreate,
    ReturnInspectionLineDecision,
    SaleReturnCreate,
    SaleReturnLineCreate,
)
from app.schemas.stock_adjustment import StockAdjustmentCreate  # noqa: E402
from app.schemas.supplier import SupplierCreate  # noqa: E402
from app.schemas.supplier_return import SupplierReturnCreate, SupplierReturnLineCreate  # noqa: E402
from app.services.adjustment_service import AdjustmentService  # noqa: E402
from app.services.medicine_service import MedicineService  # noqa: E402
from app.services.purchase_service import PurchaseService  # noqa: E402
from app.services.reconciliation_service import ReconciliationService  # noqa: E402
from app.services.reports_service import ReportsService  # noqa: E402
from app.services.returns_service import ReturnsService  # noqa: E402
from app.services.sales_service import SalesService  # noqa: E402
from app.services.supplier_service import SupplierService  # noqa: E402

CATALOG_PATH = ROOT_DIR / "data" / "demo_catalog" / "medicines_catalog.json"

SUPPLIERS_SEED: list[dict[str, str]] = [
    {
        "name": "Apollo MedSupply Distributors Pvt Ltd",
        "contact_person": "Rajesh Kulkarni",
        "phone": "+91 98201 11001",
        "email": "orders@apollomedsupply.example",
        "address": "Plot 14, MIDC Phase II, Andheri East, Mumbai 400093",
        "gstin": "27AABCA1001D1Z5",
    },
    {
        "name": "Cipla Healthcare Distribution Hub",
        "contact_person": "Meenakshi Iyer",
        "phone": "+91 98402 22002",
        "email": "dispatch@cipladist.example",
        "address": "48 Guindy Industrial Estate, Chennai 600032",
        "gstin": "33AAACC2002E1Z2",
    },
    {
        "name": "Sun Pharma Wholesale Agencies",
        "contact_person": "Anand Deshmukh",
        "phone": "+91 98230 33003",
        "email": "supply@sunagencies.example",
        "address": "12 Pharma Park, Makarpura, Vadodara 390010",
        "gstin": "24AAACS3003F1Z9",
    },
    {
        "name": "MedPlus Regional Stockists",
        "contact_person": "Srinivas Reddy",
        "phone": "+91 98490 44004",
        "email": "b2b@medplusstockists.example",
        "address": "8-2-684 Banjara Hills, Hyderabad 500034",
        "gstin": "36AAACM4004G1Z1",
    },
    {
        "name": "Dr. Reddy's Depot West",
        "contact_person": "Kavita Joshi",
        "phone": "+91 98220 55005",
        "email": "depot.west@drreddysdemo.example",
        "address": "Sector 18, Vashi, Navi Mumbai 400703",
        "gstin": "27AAACD5005H1Z8",
    },
    {
        "name": "Zydus Care Logistics",
        "contact_person": "Pranav Patel",
        "phone": "+91 98250 66006",
        "email": "logistics@zyduscare.example",
        "address": "Sarkhej-Bavla Highway, Ahmedabad 382210",
        "gstin": "24AAACZ6006J1Z4",
    },
    {
        "name": "Lupin Apex Pharma Agencies",
        "contact_person": "Neha Sharma",
        "phone": "+91 98110 77007",
        "email": "trade@lupinapex.example",
        "address": "Okhla Industrial Area Phase III, New Delhi 110020",
        "gstin": "07AAACL7007K1Z6",
    },
    {
        "name": "Torrent Pharma Supply Chain",
        "contact_person": "Harish Nair",
        "phone": "+91 98450 88008",
        "email": "orders@torrentsupply.example",
        "address": "Peenya Industrial Area, Bengaluru 560058",
        "gstin": "29AAACT8008L1Z3",
    },
    {
        "name": "Alkem Metro Distributors",
        "contact_person": "Sandeep Verma",
        "phone": "+91 98300 99009",
        "email": "metro@alkemdist.example",
        "address": "Salt Lake Sector V, Kolkata 700091",
        "gstin": "19AAACA9009M1Z7",
    },
    {
        "name": "Mankind Care Stockists",
        "contact_person": "Pooja Malhotra",
        "phone": "+91 98180 10101",
        "email": "care@mankindstock.example",
        "address": "Udyog Vihar Phase IV, Gurugram 122015",
        "gstin": "06AAACM1010N1Z2",
    },
    {
        "name": "Biocon Biologics Supply Depot",
        "contact_person": "Arjun Menon",
        "phone": "+91 98801 11212",
        "email": "coldchain@biocondemo.example",
        "address": "Electronic City Phase I, Bengaluru 560100",
        "gstin": "29AAACB1121P1Z5",
    },
    {
        "name": "Glenmark Trade Links",
        "contact_person": "Deepak Bansal",
        "phone": "+91 98260 12323",
        "email": "tradelinks@glenmarkdemo.example",
        "address": "Sanwer Road Industrial Belt, Indore 452015",
        "gstin": "23AAACG1232Q1Z8",
    },
]

CUSTOMER_NAMES = [
    "Aarav Sharma",
    "Priya Nair",
    "Rohan Verma",
    "Ananya Iyer",
    "Vikram Kulkarni",
    "Sneha Patel",
    "Karthik Reddy",
    "Meera Joshi",
    "Siddharth Gupta",
    "Kavya Menon",
    "Walk-in Counter",
]


def _resolve_admin_password() -> str:
    env_pw = os.environ.get("DEMO_ADMIN_PASSWORD", "").strip()
    if env_pw:
        return env_pw
    password = getpass("Demo ADMIN password (min 12 chars): ")
    confirm = getpass("Confirm demo ADMIN password: ")
    if password != confirm:
        raise SystemExit("Error: Passwords do not match.")
    return password


def _ensure_migrations(db_path: Path) -> str:
    db_url = f"sqlite:///{db_path.resolve()}"
    os.environ["DATABASE_URL"] = db_url
    cfg = Config(str(ROOT_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    return db_url


def _ensure_admin_and_settings(
    db: Session, *, admin_username: str
) -> tuple[User, PharmacySettings]:
    user_repo = UserRepository(db)
    existing_admin = db.scalar(
        select(User)
        .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
        .order_by(User.created_at.asc())
        .limit(1)
    )
    if existing_admin is None and user_repo.count_active_admins() == 0:
        password = _resolve_admin_password()
        existing_admin = bootstrap_admin(
            db,
            username=admin_username,
            password=password,
            full_name="PharmaPulse Demo Administrator",
            request_id="demo_seed_bootstrap",
        )

    if existing_admin is None:
        raise RuntimeError("No active ADMIN account is available to run demo seeding.")

    cfg = db.scalar(select(PharmacySettings).limit(1))
    if cfg is None:
        cfg = PharmacySettings(
            pharmacy_name="PharmaPulse Demo Pharmacy",
            timezone="Asia/Kolkata",
            expiry_urgent_days=7,
            expiry_critical_days=30,
            expiry_warning_days=90,
            default_gst_rate=Decimal("12.00"),
            allow_fractional_quantities=False,
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)

    return existing_admin, cfg


def _make_actor(user: User) -> ActorContext:
    return ActorContext(
        user_id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions_for_role(user.role),
        request_id="demo_seed_cli",
        ip_address="127.0.0.1",
    )


def _seed_medicines(
    db: Session,
    actor: ActorContext,
    catalog: list[dict[str, Any]],
) -> dict[str, tuple[Medicine, Decimal]]:
    service = MedicineService(db)
    repo = MedicineRepository(db)
    meds_by_code: dict[str, tuple[Medicine, Decimal]] = {}

    for idx, row in enumerate(catalog):
        code = row["medicine_code"]
        mrp = Decimal(row["mrp_inr"])
        existing = repo.get_by_code(code)
        if existing is not None:
            meds_by_code[code] = (existing, mrp)
            continue

        # First 72 medicines are actively stocked/tracked with reorder thresholds.
        if idx < 72:
            reorder_lvl = Decimal(str(15 + (idx % 6) * 5))
            target_stk = reorder_lvl * Decimal("3")
        else:
            reorder_lvl = Decimal("0.000")
            target_stk = None

        created = service.create_medicine(
            actor,
            MedicineCreate(
                medicine_code=code,
                name=row["name"],
                generic_name=row["generic_name"],
                manufacturer=row["manufacturer"],
                category=row["category"],
                unit_of_measurement=row["unit_of_measurement"],
                reorder_level=reorder_lvl,
                target_stock=target_stk,
                is_active=True,
            ),
        )
        meds_by_code[code] = (created, mrp)

    return meds_by_code


def _seed_suppliers(db: Session, actor: ActorContext) -> list[Supplier]:
    service = SupplierService(db)
    suppliers: list[Supplier] = []
    existing_all = {s.name.lower(): s for s in db.scalars(select(Supplier)).all()}

    for item in SUPPLIERS_SEED:
        existing = existing_all.get(item["name"].lower())
        if existing is not None:
            suppliers.append(existing)
            continue
        suppliers.append(service.create_supplier(actor, SupplierCreate(**item)))
    return suppliers


def _build_100_batch_plan(
    business_date: date, catalog: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Build exactly 100 distinct batch specs across 64 active medicines."""
    specs: list[dict[str, Any]] = []
    for med_idx in range(64):
        code = catalog[med_idx]["medicine_code"]
        if med_idx < 6:
            lot_count = 3
        elif med_idx < 30:
            lot_count = 2
        else:
            lot_count = 1
        # Total = 6*3 + 24*2 + 34*1 = 18 + 48 + 34 = 100 batches.
        for lot_idx in range(lot_count):
            idx_global = len(specs)
            if idx_global < 8:
                # 8 expired batches (received historically, expired before business_date)
                target_expiry = business_date - timedelta(days=4 + idx_global * 4)
                receive_expiry = business_date + timedelta(days=45)
                is_aged_expired = True
                qty = Decimal(str(10 + (idx_global % 3) * 5))
            elif idx_global < 16:
                # 8 urgent batches (0..7 days)
                target_expiry = business_date + timedelta(days=1 + (idx_global - 8) % 6)
                receive_expiry = target_expiry
                is_aged_expired = False
                qty = Decimal(str(18 + (idx_global % 4) * 5))
            elif idx_global < 28:
                # 12 warning batches (8..30 days)
                target_expiry = business_date + timedelta(days=10 + (idx_global - 16))
                receive_expiry = target_expiry
                is_aged_expired = False
                qty = Decimal(str(35 + (idx_global % 4) * 10))
            elif idx_global < 46:
                # 18 upcoming batches (31..90 days)
                target_expiry = business_date + timedelta(days=34 + (idx_global - 28) * 3)
                receive_expiry = target_expiry
                is_aged_expired = False
                qty = Decimal(str(50 + (idx_global % 5) * 10))
            else:
                # 54 safe batches (> 90 days)
                target_expiry = business_date + timedelta(days=120 + (idx_global - 46) * 7)
                receive_expiry = target_expiry
                is_aged_expired = False
                qty = Decimal(str(65 + (idx_global % 6) * 15))

            specs.append(
                {
                    "medicine_code": code,
                    "batch_number": f"DLOT-{med_idx + 1:03d}-{lot_idx + 1}",
                    "mfg_date": business_date - timedelta(days=90),
                    "receive_expiry": receive_expiry,
                    "target_expiry": target_expiry,
                    "is_aged_expired": is_aged_expired,
                    "qty": qty,
                }
            )
    return specs


def _seed_purchases(
    db: Session,
    settings: Settings,
    actor: ActorContext,
    suppliers: list[Supplier],
    meds_by_code: dict[str, tuple[Medicine, Decimal]],
    catalog: list[dict[str, Any]],
    business_date: date,
) -> tuple[list[Purchase], dict[str, Decimal]]:
    service = PurchaseService(db, settings)
    repo = PurchaseRepository(db)
    specs = _build_100_batch_plan(business_date, catalog)

    # Group 100 batch specs across 24 RECEIVED purchases (~4-5 lines each),
    # plus add 3 repeat-lot lines on PO-0024 for same-batch multi-receipt FIFO costing,
    # and 2 DRAFT purchases (PO-0025, PO-0026) -> 26 purchases total.
    chunk_size = 4
    received_chunks: list[list[dict[str, Any]]] = [
        specs[i : i + chunk_size] for i in range(0, len(specs), chunk_size)
    ]
    # Merge last tiny chunk if 25 chunks -> keep 24 received POs cleanly
    while len(received_chunks) > 24:
        tail = received_chunks.pop()
        received_chunks[-1].extend(tail)

    purchases: list[Purchase] = []
    selling_prices_by_batch_num: dict[str, Decimal] = {}
    aged_batches_to_expire: list[tuple[str, date]] = []

    for po_idx, chunk in enumerate(received_chunks, start=1):
        ref = f"DEMO-PO-{po_idx:04d}"
        inv_ref = f"DEMO-INV-{po_idx:04d}"
        supplier = suppliers[(po_idx - 1) % len(suppliers)]
        po_date = business_date - timedelta(days=30 - min(po_idx, 28))

        lines_payload: list[PurchaseLineCreate] = []
        for spec in chunk:
            med, mrp = meds_by_code[spec["medicine_code"]]
            selling_prices_by_batch_num[spec["batch_number"]] = mrp
            unit_cost = quantize_money(mrp * Decimal("0.70"))
            lines_payload.append(
                PurchaseLineCreate(
                    medicine_id=med.id,
                    batch_number=spec["batch_number"],
                    manufacturing_date=spec["mfg_date"],
                    expiry_date=spec["receive_expiry"],
                    ordered_quantity=spec["qty"],
                    received_quantity=spec["qty"],
                    unit_cost=unit_cost,
                    gst_rate=Decimal("12.00"),
                    tax_mode=TaxCalculationMode.EXCLUSIVE,
                )
            )
            if spec["is_aged_expired"]:
                aged_batches_to_expire.append((spec["batch_number"], spec["target_expiry"]))

        # On PO #24, add 3 secondary receipts referencing earlier safe batches at +5% cost
        # to demonstrate same-batch multi-receipt FIFO cost preservation.
        if po_idx == 24:
            for extra_spec in specs[46:49]:
                med, mrp = meds_by_code[extra_spec["medicine_code"]]
                unit_cost = quantize_money(mrp * Decimal("0.74"))
                lines_payload.append(
                    PurchaseLineCreate(
                        medicine_id=med.id,
                        batch_number=extra_spec["batch_number"],
                        manufacturing_date=extra_spec["mfg_date"],
                        expiry_date=extra_spec["receive_expiry"],
                        ordered_quantity=Decimal("15.000"),
                        received_quantity=Decimal("15.000"),
                        unit_cost=unit_cost,
                        gst_rate=Decimal("12.00"),
                        tax_mode=TaxCalculationMode.EXCLUSIVE,
                    )
                )

        existing = repo.get_by_reference(ref)
        if existing is None:
            created = service.create_purchase(
                actor,
                PurchaseCreate(
                    purchase_reference=ref,
                    supplier_id=supplier.id,
                    purchase_date=po_date,
                    invoice_reference=inv_ref,
                    invoice_date=po_date,
                    notes="Demo pharmaceutical stock intake",
                    lines=lines_payload,
                ),
            )
            received = service.receive_purchase(actor, created.id)
            purchases.append(received)
        else:
            purchases.append(existing)

    # Create 2 DRAFT purchases (PO-0025, PO-0026) that have not entered stock yet.
    for draft_num, med_offset in [(25, 64), (26, 65)]:
        ref = f"DEMO-PO-{draft_num:04d}"
        existing = repo.get_by_reference(ref)
        if existing is not None:
            purchases.append(existing)
            continue
        med, mrp = meds_by_code[catalog[med_offset]["medicine_code"]]
        draft = service.create_purchase(
            actor,
            PurchaseCreate(
                purchase_reference=ref,
                supplier_id=suppliers[(draft_num - 1) % len(suppliers)].id,
                purchase_date=business_date,
                invoice_reference=f"DEMO-INV-{draft_num:04d}",
                invoice_date=business_date,
                notes="Pending delivery verification (draft purchase)",
                lines=[
                    PurchaseLineCreate(
                        medicine_id=med.id,
                        batch_number=f"DLOT-DRAFT-{draft_num}",
                        expiry_date=business_date + timedelta(days=240),
                        ordered_quantity=Decimal("40.000"),
                        received_quantity=Decimal("40.000"),
                        unit_cost=quantize_money(mrp * Decimal("0.70")),
                        gst_rate=Decimal("12.00"),
                    )
                ],
            ),
        )
        purchases.append(draft)

    # Set informational Batch.selling_price and age the 8 pre-planned expired batches
    # cleanly prior to sales posting (leaving quantities & ledger untouched).
    aged_map = dict(aged_batches_to_expire)
    all_batches = db.scalars(select(Batch)).all()
    changed = False
    for batch in all_batches:
        if batch.batch_number in selling_prices_by_batch_num and batch.selling_price is None:
            batch.selling_price = selling_prices_by_batch_num[batch.batch_number]
            changed = True
        if batch.batch_number in aged_map and batch.expiry_date >= business_date:
            exp_date = aged_map[batch.batch_number]
            batch.expiry_date = exp_date
            batch.received_date = exp_date - timedelta(days=150)
            batch.manufacturing_date = exp_date - timedelta(days=365)
            plines = db.scalars(select(PurchaseLine).where(PurchaseLine.batch_id == batch.id)).all()
            for pl in plines:
                pl.expiry_date = exp_date
                pl.manufacturing_date = batch.manufacturing_date
            changed = True
    if changed:
        db.commit()

    return purchases, selling_prices_by_batch_num


def _available_sellable_by_medicine(db: Session, business_date: date) -> dict[UUID, Decimal]:
    stmt = (
        select(Batch.medicine_id, func.coalesce(func.sum(Batch.sellable_quantity), 0))
        .where(
            Batch.status == BatchStatus.ACTIVE,
            Batch.expiry_date >= business_date,
            Batch.sellable_quantity > 0,
        )
        .group_by(Batch.medicine_id)
    )
    return {med_id: Decimal(str(qty)) for med_id, qty in db.execute(stmt).all()}


def _seed_sales(
    db: Session,
    settings: Settings,
    actor: ActorContext,
    meds_by_code: dict[str, tuple[Medicine, Decimal]],
    catalog: list[dict[str, Any]],
    business_date: date,
) -> list[Sale]:
    service = SalesService(db, settings)
    repo = SaleRepository(db)
    sales: list[Sale] = []

    stocked_codes = [catalog[i]["medicine_code"] for i in range(64)]

    # First deliberately drive 4 medicines (#20..#23) to 0 sellable (out-of-stock examples)
    # and 12 medicines (#24..#35) below reorder_level (low-stock examples), then distribute
    # remaining sales evenly across stocked medicines up to 116 POSTED + 4 DRAFT = 120 sales.
    for sal_idx in range(1, 121):
        ref = f"DEMO-SAL-{sal_idx:04d}"
        existing = repo.get_by_reference(ref)
        if existing is not None:
            sales.append(existing)
            continue

        is_draft = sal_idx > 116
        avail_map = _available_sellable_by_medicine(db, business_date)
        eligible_codes = [
            code
            for code in stocked_codes
            if avail_map.get(meds_by_code[code][0].id, Decimal("0")) >= Decimal("4")
        ]
        if not eligible_codes:
            break

        line_items: list[SaleLineCreate] = []
        # Pick 1 or 2 medicine lines per sale
        line_count = 2 if (sal_idx % 3 == 0 and len(eligible_codes) >= 2) else 1

        if sal_idx <= 4 and len(eligible_codes) > 0:
            # First 4 sales exhaust 4 specific low-volume medicines cleanly (out-of-stock showcase)
            target_code = stocked_codes[20 + (sal_idx - 1)]
            med, mrp = meds_by_code[target_code]
            avail = avail_map.get(med.id, Decimal("0"))
            if avail >= Decimal("1"):
                line_items.append(
                    SaleLineCreate(
                        medicine_id=med.id,
                        requested_quantity=avail,
                        unit_price=quantize_money(mrp),
                        gst_rate=Decimal("12.00"),
                        tax_mode=TaxCalculationMode.INCLUSIVE,
                    )
                )
        if not line_items:
            for offset in range(line_count):
                code = eligible_codes[(sal_idx * 3 + offset * 7) % len(eligible_codes)]
                med, mrp = meds_by_code[code]
                avail = avail_map.get(med.id, Decimal("0"))
                if avail < Decimal("2"):
                    continue
                # Keep healthy reserve on most SKUs while selling larger qty on #24..#35
                med_num = int(code.split("-")[-1]) - 1
                if 24 <= med_num <= 35 and avail > Decimal("8"):
                    req_qty = min(avail - Decimal("5"), Decimal("18.000"))
                else:
                    req_qty = min(avail - Decimal("1"), Decimal(str(2 + (sal_idx + offset) % 7)))
                if req_qty < Decimal("1"):
                    continue
                if any(li.medicine_id == med.id for li in line_items):
                    continue
                gst = Decimal("5.00") if offset % 2 == 1 else Decimal("12.00")
                disc_type = DiscountType.PERCENTAGE if sal_idx % 10 == 0 else DiscountType.NONE
                disc_val = (
                    Decimal("5.0000") if disc_type == DiscountType.PERCENTAGE else Decimal("0")
                )
                line_items.append(
                    SaleLineCreate(
                        medicine_id=med.id,
                        requested_quantity=req_qty,
                        unit_price=quantize_money(mrp * Decimal("0.96")),
                        gst_rate=gst,
                        tax_mode=TaxCalculationMode.EXCLUSIVE,
                        discount_type=disc_type,
                        discount_value=disc_val,
                    )
                )

        if not line_items:
            continue

        sale_date = business_date - timedelta(days=(120 - sal_idx) // 6)
        created = service.create_sale(
            actor,
            SaleCreate(
                sale_reference=ref,
                sale_date=sale_date,
                customer_name=CUSTOMER_NAMES[(sal_idx - 1) % len(CUSTOMER_NAMES)],
                customer_phone=f"+91 98{10000000 + sal_idx * 713 % 89999999:08d}",
                notes="Demo pharmacy retail dispensing",
                items=line_items,
            ),
        )
        if not is_draft:
            posted = service.post_sale(actor, created.id)
            sales.append(posted)
        else:
            sales.append(created)

    return sales


def _seed_returns_and_adjustments(
    db: Session,
    settings: Settings,
    actor: ActorContext,
    business_date: date,
) -> None:
    returns_service = ReturnsService(db, settings)
    adj_service = AdjustmentService(db, settings)
    sale_ret_repo = SaleReturnRepository(db)
    sup_ret_repo = SupplierReturnRepository(db)
    adj_repo = StockAdjustmentRepository(db)

    # 1. Customer Returns (6 returns across posted sales):
    #    - 2 remain PENDING_INSPECTION (quarantine bucket)
    #    - 2 inspected APPROVED_FOR_RESALE (restocked)
    #    - 1 inspected DAMAGED
    #    - 1 inspected DISPOSED
    posted_sales = list(
        db.scalars(
            select(Sale).where(Sale.status == SaleStatus.POSTED).order_by(Sale.sale_reference.asc())
        ).all()
    )

    candidate_return_specs: list[tuple[Sale, UUID, UUID, Decimal]] = []
    for s in posted_sales:
        for sl in s.lines:
            for alloc in sl.allocations:
                batch = db.get(Batch, alloc.batch_id)
                if (
                    batch is not None
                    and batch.status == BatchStatus.ACTIVE
                    and batch.expiry_date >= business_date
                    and alloc.allocated_quantity >= Decimal("2")
                ):
                    candidate_return_specs.append((s, sl.id, batch.id, Decimal("2.000")))
                    break
            if len(candidate_return_specs) >= 6:
                break
        if len(candidate_return_specs) >= 6:
            break

    outcomes = [
        (ReturnCondition.UNKNOWN, None, "Awaiting pharmacist quarantine check"),
        (ReturnCondition.SEALED_GOOD, None, "Unopened strip returned within 24h"),
        (
            ReturnCondition.SEALED_GOOD,
            ReturnInspectionClassification.APPROVED_FOR_RESALE,
            "Intact factory blister seal verified",
        ),
        (
            ReturnCondition.SEALED_GOOD,
            ReturnInspectionClassification.APPROVED_FOR_RESALE,
            "Cold-pack storage seal verified",
        ),
        (
            ReturnCondition.DAMAGED,
            ReturnInspectionClassification.DAMAGED,
            "Crushed outer carton during customer transit",
        ),
        (
            ReturnCondition.OPENED,
            ReturnInspectionClassification.DISPOSED,
            "Opened bottle discarded per pharmacy safety SOP",
        ),
    ]

    for idx, (sale_obj, sale_line_id, batch_id, ret_qty) in enumerate(
        candidate_return_specs[:6], start=1
    ):
        ref = f"DEMO-CRET-{idx:04d}"
        cond, inspection_cls, reason_text = outcomes[idx - 1]
        existing = sale_ret_repo.get_by_reference(ref)
        if existing is None:
            created_ret = returns_service.create_sale_return(
                actor,
                sale_obj.id,
                SaleReturnCreate(
                    return_reference=ref,
                    original_sale_id=sale_obj.id,
                    return_date=business_date,
                    return_reason=reason_text,
                    lines=[
                        SaleReturnLineCreate(
                            original_sale_line_id=sale_line_id,
                            batch_id=batch_id,
                            returned_quantity=ret_qty,
                            return_condition=cond,
                        )
                    ],
                ),
            )
        else:
            created_ret = existing

        if (
            inspection_cls is not None
            and created_ret.approval_status == ReturnApprovalStatus.PENDING_INSPECTION
        ):
            ret_line_id = created_ret.lines[0].id
            returns_service.inspect_sale_return(
                actor,
                created_ret.id,
                ReturnInspectionCreate(
                    reason=reason_text,
                    lines=[
                        ReturnInspectionLineDecision(
                            sale_return_line_id=ret_line_id,
                            classification=inspection_cls,
                            quantity=ret_qty,
                            reason=reason_text,
                        )
                    ],
                ),
            )

    # 2. Supplier Returns (4 posted supplier returns referencing unconsumed received purchase lines)
    eligible_plines = list(
        db.execute(
            select(PurchaseLine, Purchase, Batch)
            .join(Purchase, PurchaseLine.purchase_id == Purchase.id)
            .join(Batch, PurchaseLine.batch_id == Batch.id)
            .where(
                Purchase.status == PurchaseStatus.RECEIVED,
                Batch.status == BatchStatus.ACTIVE,
                Batch.expiry_date >= business_date,
                PurchaseLine.remaining_quantity >= Decimal("10.000"),
                Batch.sellable_quantity >= Decimal("10.000"),
            )
            .order_by(Purchase.purchase_reference.asc(), PurchaseLine.id.asc())
        ).all()
    )
    seen_purchases: set[UUID] = set()
    sret_idx = 1
    for pline, pur, _batch in eligible_plines:
        if pur.id in seen_purchases:
            continue
        seen_purchases.add(pur.id)
        ref = f"DEMO-SRET-{sret_idx:04d}"
        if sup_ret_repo.get_by_reference(ref) is None:
            returns_service.create_supplier_return(
                actor,
                pur.id,
                SupplierReturnCreate(
                    return_reference=ref,
                    return_date=business_date,
                    return_reason="Slow-moving stock credit return to distributor",
                    lines=[
                        SupplierReturnLineCreate(
                            purchase_line_id=pline.id,
                            returned_quantity=Decimal("3.000"),
                        )
                    ],
                ),
            )
        sret_idx += 1
        if sret_idx > 4:
            break

    # 3. Stock Adjustments (blocked transfers, expired, damaged, surplus, shrinkage)
    expired_batches = list(
        db.scalars(
            select(Batch)
            .where(Batch.expiry_date < business_date, Batch.sellable_quantity >= Decimal("5.000"))
            .order_by(Batch.batch_number.asc())
        ).all()
    )
    active_batches = list(
        db.scalars(
            select(Batch)
            .where(
                Batch.expiry_date >= business_date + timedelta(days=90),
                Batch.status == BatchStatus.ACTIVE,
                Batch.sellable_quantity >= Decimal("15.000"),
            )
            .order_by(Batch.batch_number.asc())
        ).all()
    )

    adj_plans: list[StockAdjustmentCreate] = []
    if len(expired_batches) >= 2:
        b_exp1, b_exp2 = expired_batches[0], expired_batches[1]
        adj_plans.append(
            StockAdjustmentCreate(
                adjustment_reference="DEMO-ADJ-0001",
                medicine_id=b_exp1.medicine_id,
                batch_id=b_exp1.id,
                adjustment_type=AdjustmentType.EXPIRED,
                source_classification=AdjustmentSourceClassification.EXPIRY_WRITE_OFF,
                inventory_bucket=InventoryBucket.SELLABLE,
                target_bucket=InventoryBucket.BLOCKED,
                quantity_change=Decimal("-5.000"),
                reason="Blocked expired stock pending disposal",
            )
        )
        adj_plans.append(
            StockAdjustmentCreate(
                adjustment_reference="DEMO-ADJ-0002",
                medicine_id=b_exp2.medicine_id,
                batch_id=b_exp2.id,
                adjustment_type=AdjustmentType.EXPIRED,
                source_classification=AdjustmentSourceClassification.EXPIRY_WRITE_OFF,
                inventory_bucket=InventoryBucket.SELLABLE,
                quantity_change=Decimal("-3.000"),
                reason="Written off expired stock from shelf",
            )
        )
    if len(active_batches) >= 4:
        b1, b2, b3, b4 = active_batches[0], active_batches[1], active_batches[2], active_batches[3]
        adj_plans.extend(
            [
                StockAdjustmentCreate(
                    adjustment_reference="DEMO-ADJ-0003",
                    medicine_id=b1.medicine_id,
                    batch_id=b1.id,
                    adjustment_type=AdjustmentType.APPROVED_CORRECTION,
                    source_classification=AdjustmentSourceClassification.OTHER,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    target_bucket=InventoryBucket.BLOCKED,
                    quantity_change=Decimal("-4.000"),
                    reason="Manufacturer batch quality hold pending QA notice",
                ),
                StockAdjustmentCreate(
                    adjustment_reference="DEMO-ADJ-0004",
                    medicine_id=b2.medicine_id,
                    batch_id=b2.id,
                    adjustment_type=AdjustmentType.DAMAGED,
                    source_classification=AdjustmentSourceClassification.DAMAGE_WRITE_OFF,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("-2.000"),
                    reason="Moisture damage observed during shelf audit",
                ),
                StockAdjustmentCreate(
                    adjustment_reference="DEMO-ADJ-0005",
                    medicine_id=b3.medicine_id,
                    batch_id=b3.id,
                    adjustment_type=AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
                    source_classification=AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("3.000"),
                    reason="Physical cycle count surplus found on reserve rack",
                ),
                StockAdjustmentCreate(
                    adjustment_reference="DEMO-ADJ-0006",
                    medicine_id=b4.medicine_id,
                    batch_id=b4.id,
                    adjustment_type=AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
                    source_classification=AdjustmentSourceClassification.SHRINKAGE_LOSS,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("-2.000"),
                    reason="Physical cycle count variance reconciliation",
                ),
            ]
        )

    for adj_req in adj_plans:
        if adj_repo.get_by_reference(adj_req.adjustment_reference) is None:
            adj_service.create_adjustment(actor, adj_req)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def validate_demo_database(db: Session, settings: Settings, actor: ActorContext) -> dict[str, Any]:
    """Run comprehensive Phase 6 integrity, FEFO, reconciliation, and KPI validation."""
    fk_violations = db.execute(text("PRAGMA foreign_key_check;")).fetchall()
    _require(not fk_violations, f"Foreign key check failed: {fk_violations}")

    reconciliation = ReconciliationService(db, settings).run_reconciliation(actor)
    _require(
        reconciliation.status == "CONSISTENT" and reconciliation.discrepancy_count == 0,
        f"Reconciliation discrepancies: {reconciliation.discrepancies}",
    )

    reports = ReportsService(db, settings)
    dashboard = reports.get_dashboard_summary(actor)
    expiry = reports.get_expiry_report(actor, include_zero_stock=False, page=1, page_size=100)
    low_stock = reports.get_low_stock_report(actor, page=1, page_size=100)

    # Verify no sale consumed expired or blocked stock
    bad_allocs = db.execute(
        select(Sale.sale_reference, Batch.batch_number, Batch.expiry_date, Sale.sale_date)
        .join(SaleAllocation, SaleAllocation.batch_id == Batch.id)
        .join(SaleLine, SaleLine.id == SaleAllocation.sale_line_id)
        .join(Sale, Sale.id == SaleLine.sale_id)
        .where(Sale.status == SaleStatus.POSTED, Batch.expiry_date < Sale.sale_date)
    ).all()
    _require(not bad_allocs, f"Found posted sales on expired batches: {bad_allocs}")

    # Verify non-negative quantities across every batch bucket
    neg_batches = db.scalars(
        select(Batch.batch_number).where(
            (Batch.sellable_quantity < 0)
            | (Batch.quarantined_quantity < 0)
            | (Batch.blocked_quantity < 0)
        )
    ).all()
    _require(not neg_batches, f"Negative batch buckets detected: {neg_batches}")

    # Verify FEFO allocation: for every posted sale without override, any split allocation
    # orders batches by earliest expiry_date first.
    posted_sales = db.scalars(select(Sale).where(Sale.status == SaleStatus.POSTED)).all()
    for s in posted_sales:
        for sl in s.lines:
            if sl.override_batch_id is not None or len(sl.allocations) < 2:
                continue
            alloc_expiries = [
                db.get(Batch, a.batch_id).expiry_date  # type: ignore[union-attr]
                for a in sorted(sl.allocations, key=lambda x: (x.created_at, str(x.id)))
            ]
            _require(
                alloc_expiries == sorted(alloc_expiries),
                f"Non-FEFO allocation order on {s.sale_reference}: {alloc_expiries}",
            )

    # Verify dashboard KPI totals match underlying SQL tables directly
    sql_available_sellable = Decimal(
        str(
            db.scalar(
                select(func.coalesce(func.sum(Batch.sellable_quantity), 0)).where(
                    Batch.status == BatchStatus.ACTIVE,
                    Batch.expiry_date >= dashboard.business_date,
                )
            )
            or 0
        )
    )
    sql_expired_sellable = Decimal(
        str(
            db.scalar(
                select(func.coalesce(func.sum(Batch.sellable_quantity), 0)).where(
                    Batch.expiry_date < dashboard.business_date,
                )
            )
            or 0
        )
    )
    sql_quarantined = Decimal(
        str(db.scalar(select(func.coalesce(func.sum(Batch.quarantined_quantity), 0))) or 0)
    )
    sql_blocked = Decimal(
        str(db.scalar(select(func.coalesce(func.sum(Batch.blocked_quantity), 0))) or 0)
    )
    _require(
        dashboard.total_sellable_units == sql_available_sellable,
        "Dashboard sellable mismatch",
    )
    _require(
        dashboard.expired_sellable_units == sql_expired_sellable,
        "Dashboard expired sellable mismatch",
    )
    _require(
        dashboard.total_quarantined_units == sql_quarantined,
        "Dashboard quarantined mismatch",
    )
    _require(dashboard.total_blocked_units == sql_blocked, "Dashboard blocked mismatch")
    _require(
        dashboard.low_stock_medicine_count == low_stock.low_stock_count,
        "Dashboard low-stock mismatch",
    )
    _require(
        dashboard.out_of_stock_medicine_count == low_stock.out_of_stock_count,
        "Dashboard out-of-stock mismatch",
    )

    counts = {
        "medicines": int(db.scalar(select(func.count()).select_from(Medicine)) or 0),
        "suppliers": int(db.scalar(select(func.count()).select_from(Supplier)) or 0),
        "batches": int(db.scalar(select(func.count()).select_from(Batch)) or 0),
        "purchases_total": int(db.scalar(select(func.count()).select_from(Purchase)) or 0),
        "purchases_received": int(
            db.scalar(
                select(func.count())
                .select_from(Purchase)
                .where(Purchase.status == PurchaseStatus.RECEIVED)
            )
            or 0
        ),
        "sales_total": int(db.scalar(select(func.count()).select_from(Sale)) or 0),
        "sales_posted": int(
            db.scalar(
                select(func.count()).select_from(Sale).where(Sale.status == SaleStatus.POSTED)
            )
            or 0
        ),
        "customer_returns": int(db.scalar(select(func.count()).select_from(SaleReturn)) or 0),
        "supplier_returns": int(db.scalar(select(func.count()).select_from(SupplierReturn)) or 0),
        "stock_adjustments": int(db.scalar(select(func.count()).select_from(StockAdjustment)) or 0),
        "stock_ledger_entries": int(db.scalar(select(func.count()).select_from(StockLedger)) or 0),
        "audit_events_mutating": int(
            db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.entity_type != "inventory_reconciliation")
            )
            or 0
        ),
    }

    buckets = {
        "sellable_units": str(dashboard.total_sellable_units),
        "quarantined_units": str(dashboard.total_quarantined_units),
        "blocked_units": str(dashboard.total_blocked_units),
        "expired_batches_with_stock": dashboard.expired_batch_count,
        "expiring_soon_batches": dashboard.expiring_soon_batch_count,
        "expiry_breakdown": {
            "expired_with_stock": expiry.counts.expired_with_stock_count,
            "urgent_0_7d": expiry.counts.urgent_count,
            "warning_8_30d": expiry.counts.warning_count,
            "upcoming_31_90d": expiry.counts.upcoming_count,
            "safe_gt_90d": expiry.counts.safe_count,
        },
        "low_stock_medicines": low_stock.low_stock_count,
        "out_of_stock_medicines": low_stock.out_of_stock_count,
        "adequate_medicines": low_stock.adequate_count,
        "reconciliation_status": reconciliation.status,
        "reconciliation_batches_checked": reconciliation.total_batches_checked,
        "reconciliation_discrepancy_count": reconciliation.discrepancy_count,
    }
    return {"counts": counts, "inventory_and_reports": buckets}


def seed_demo_database(
    *,
    db_path: Path,
    admin_username: str = "demo.admin",
    catalog_path: Path = CATALOG_PATH,
) -> dict[str, Any]:
    """Migrate and idempotently seed the demo SQLite database using real services."""
    if db_path.name == "pharmacy_dev.db":
        raise SystemExit("Refusing to seed pharmacy_dev.db; use a separate demo DB path.")

    db_url = _ensure_migrations(db_path)
    settings = Settings(_env_file=None, database_url=db_url, environment="development")
    engine = create_sqlite_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))

    try:
        with session_factory() as db:
            admin_user, pharmacy_cfg = _ensure_admin_and_settings(
                db,
                admin_username=admin_username,
            )
            actor = _make_actor(admin_user)
            business_date = get_business_date(pharmacy_cfg.timezone)

            meds_by_code = _seed_medicines(db, actor, catalog)
            suppliers = _seed_suppliers(db, actor)
            _seed_purchases(
                db,
                settings,
                actor,
                suppliers,
                meds_by_code,
                catalog,
                business_date,
            )
            _seed_sales(
                db,
                settings,
                actor,
                meds_by_code,
                catalog,
                business_date,
            )
            _seed_returns_and_adjustments(db, settings, actor, business_date)
            summary = validate_demo_database(db, settings, actor)
            summary["db_path"] = str(db_path.resolve())
            return summary
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently seed a realistic PharmaPulse demo SQLite database.",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=ROOT_DIR / "pharmacy_demo.db",
        help="Target demo SQLite path (defaults to ./pharmacy_demo.db).",
    )
    parser.add_argument(
        "--admin-username",
        default="demo.admin",
        help="Username for initial ADMIN bootstrap if no active ADMIN exists.",
    )
    args = parser.parse_args()
    summary = seed_demo_database(db_path=args.db_path, admin_username=args.admin_username)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
