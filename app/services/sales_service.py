"""Application service for sales lifecycle, FEFO/FIFO allocation, COGS, and reversal."""

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    DomainValidationError,
    ResourceNotFoundError,
)
from app.core.idempotency import IdempotencyService, compute_request_hash
from app.core.permissions import (
    ActorContext,
    Permission,
    project_sale_for_actor,
    require_permission,
)
from app.db.session import transaction_scope
from app.domain.expiry import get_business_date
from app.domain.fefo import (
    BatchCandidate,
    ReceiptLotCandidate,
    allocate_fefo_with_fifo_lots,
)
from app.domain.pricing import (
    calculate_line_amounts,
    calculate_sale_financials,
    quantize_money,
)
from app.domain.units import validate_quantity_for_unit
from app.models.batch import Batch
from app.models.enums import DiscountType, SaleStatus
from app.models.medicine import Medicine
from app.models.purchase import Purchase, PurchaseLine
from app.models.sale import Sale, SaleAllocation, SaleLine
from app.models.sale_return import SaleReturn
from app.models.settings import PharmacySettings
from app.repositories.batch_repository import BatchRepository
from app.repositories.medicine_repository import MedicineRepository
from app.repositories.sale_repository import SaleRepository
from app.schemas.sale import (
    SaleCreate,
    SaleInvoiceLine,
    SaleInvoiceRead,
    SaleLineCreate,
    SaleLineUpdate,
    SalePreviewAllocation,
    SalePreviewLine,
    SalePreviewResponse,
    SaleUpdate,
)
from app.services.audit_service import AuditService
from app.services.stock_ledger_service import StockLedgerService


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(UTC)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _sale_snapshot(sale: Sale) -> dict[str, Any]:
    return {
        "sale_reference": sale.sale_reference,
        "sale_date": sale.sale_date.isoformat(),
        "status": sale.status.value,
        "revenue_excl_tax": str(sale.revenue_excl_tax),
        "tax_amount": str(sale.tax_amount),
        "discount_amount": str(sale.discount_amount),
        "grand_total": str(sale.grand_total),
        "total_cogs": str(sale.total_cogs),
        "gross_profit": str(sale.gross_profit),
        "line_count": len(sale.lines),
    }


class SalesService:
    """Manages draft sales, FEFO/FIFO allocation previews, atomic posting, and reversals."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.repo = SaleRepository(db)
        self.medicine_repo = MedicineRepository(db)
        self.batch_repo = BatchRepository(db)
        self.ledger = StockLedgerService(db)
        self.audit = AuditService(db)
        self.idempotency = IdempotencyService(db)

    def _load_pharmacy_policy(self) -> tuple[date, bool, str]:
        cfg = self.db.scalar(select(PharmacySettings).limit(1))
        tz = cfg.timezone if cfg is not None else self.settings.default_pharmacy_timezone
        allow_fractional = cfg.allow_fractional_quantities if cfg is not None else False
        pharmacy_name = cfg.pharmacy_name if cfg is not None else self.settings.app_name
        return get_business_date(tz), allow_fractional, pharmacy_name

    def _validate_medicine_for_sale(
        self,
        medicine_id: UUID,
        *,
        quantity: Decimal,
        allow_fractional: bool,
    ) -> Medicine:
        medicine = self.medicine_repo.get_by_id(medicine_id)
        if medicine is None:
            raise ResourceNotFoundError(f"Medicine '{medicine_id}' not found.")
        if not medicine.is_active:
            raise DomainValidationError(
                f"Inactive medicine '{medicine.medicine_code}' cannot be sold."
            )
        validate_quantity_for_unit(
            quantity,
            medicine.unit_of_measurement,
            allow_fractional=allow_fractional,
        )
        return medicine

    def _recalculate_header_totals(self, sale: Sale, *, total_cogs: Decimal) -> None:
        financials = calculate_sale_financials(
            line_totals=[line.line_total for line in sale.lines],
            line_taxes=[line.tax_amount for line in sale.lines],
            line_discounts=[line.discount_amount for line in sale.lines],
            header_discount_type=sale.discount_type,
            header_discount_value=sale.discount_value,
            total_cogs=total_cogs,
        )
        sale.subtotal = financials.subtotal
        sale.revenue_excl_tax = financials.revenue_excl_tax
        sale.tax_amount = financials.tax_amount
        sale.discount_amount = financials.discount_amount
        sale.grand_total = financials.grand_total
        sale.total_cogs = financials.total_cogs
        sale.gross_profit = financials.gross_profit

    def _build_line(
        self,
        *,
        actor: ActorContext,
        line_data: SaleLineCreate,
        allow_fractional: bool,
    ) -> SaleLine:
        if line_data.batch_override is not None:
            require_permission(actor, Permission.SALES_OVERRIDE_FEFO)

        self._validate_medicine_for_sale(
            line_data.medicine_id,
            quantity=line_data.requested_quantity,
            allow_fractional=allow_fractional,
        )

        amounts = calculate_line_amounts(
            quantity=line_data.requested_quantity,
            unit_cost=line_data.unit_price,
            discount_type=line_data.discount_type,
            discount_value=line_data.discount_value,
            gst_rate=line_data.gst_rate,
            explicit_tax_amount=line_data.tax_amount,
            tax_mode=line_data.tax_mode,
        )

        return SaleLine(
            medicine_id=line_data.medicine_id,
            requested_quantity=line_data.requested_quantity,
            unit_price=line_data.unit_price,
            gst_rate=line_data.gst_rate,
            tax_mode=line_data.tax_mode,
            is_tax_explicit=line_data.tax_amount is not None,
            tax_amount=amounts.tax_amount,
            discount_type=line_data.discount_type,
            discount_value=line_data.discount_value,
            discount_amount=amounts.discount_amount,
            line_total=amounts.line_total,
            override_batch_id=(
                line_data.batch_override.batch_id if line_data.batch_override else None
            ),
            override_reason=(line_data.batch_override.reason if line_data.batch_override else None),
        )

    def _store_idempotency_in_tx(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        request_hash: str | None,
        status_code: int,
        sale: Sale,
    ) -> dict[str, Any]:
        body = project_sale_for_actor(sale, actor).model_dump(mode="json")
        if idempotency_key and idempotency_key.strip() and request_hash is not None:
            self.idempotency.store(
                actor_user_id=actor.user_id,
                endpoint=endpoint,
                idempotency_key=idempotency_key.strip(),
                request_hash=request_hash,
                response_status=status_code,
                response_body=body,
            )
        return body

    def execute_idempotent(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        payload_for_hash: Any,
        status_code: int,
        action_fn,
    ) -> tuple[int, dict[str, Any]]:
        """Execute a sale mutation atomically with single-transaction idempotency."""
        if not idempotency_key or not idempotency_key.strip():
            sale = action_fn(None, None)
            return status_code, project_sale_for_actor(sale, actor).model_dump(mode="json")

        key = idempotency_key.strip()
        req_hash = compute_request_hash(payload_for_hash)

        cached = self.idempotency.lookup(
            actor_user_id=actor.user_id,
            endpoint=endpoint,
            idempotency_key=key,
            request_hash=req_hash,
        )
        if cached is not None:
            return cached

        try:
            sale = action_fn(key, req_hash)
            body = project_sale_for_actor(sale, actor).model_dump(mode="json")
            return status_code, body
        except IntegrityError:
            self.db.rollback()
            replayed = self.idempotency.lookup(
                actor_user_id=actor.user_id,
                endpoint=endpoint,
                idempotency_key=key,
                request_hash=req_hash,
            )
            if replayed is not None:
                return replayed
            raise

    def create_sale(
        self,
        actor: ActorContext,
        data: SaleCreate,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> Sale:
        """Create a DRAFT sale without deducting inventory."""
        require_permission(actor, Permission.SALES_CREATE)

        with transaction_scope(self.db):
            business_date, allow_fractional, _ = self._load_pharmacy_policy()

            if self.repo.get_by_reference(data.sale_reference) is not None:
                raise ConflictError(
                    f"Sale reference '{data.sale_reference}' already exists.",
                    code="DUPLICATE_SALE_REFERENCE",
                )

            lines = [
                self._build_line(
                    actor=actor,
                    line_data=item,
                    allow_fractional=allow_fractional,
                )
                for item in data.items
            ]

            sale = Sale(
                sale_reference=data.sale_reference,
                sale_date=data.sale_date or business_date,
                status=SaleStatus.DRAFT,
                customer_name=data.customer_name,
                customer_phone=data.customer_phone,
                customer_reference=data.customer_reference,
                discount_type=data.discount_type,
                discount_value=data.discount_value,
                notes=data.notes,
                created_by=actor.user_id,
                lines=lines,
            )
            self._recalculate_header_totals(sale, total_cogs=Decimal("0.0000"))
            self.repo.add(sale)

            self.audit.record_event(
                action="SALE_CREATED",
                entity_type="sale",
                entity_id=str(sale.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_sale_snapshot(sale),
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint="POST /api/v1/sales",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=201,
                sale=sale,
            )
        return sale

    def list_sales(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
        status: SaleStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        created_by: UUID | None = None,
        search: str | None = None,
        sort_by: str = "sale_date",
        sort_dir: str = "desc",
    ) -> tuple[list[Sale], int]:
        """List, filter, search, sort, and paginate sales."""
        require_permission(actor, Permission.SALES_READ)
        return self.repo.list_sales(
            page=page,
            page_size=page_size,
            status=status,
            date_from=date_from,
            date_to=date_to,
            created_by=created_by,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    def get_sale(self, actor: ActorContext, sale_id: UUID) -> Sale:
        """Retrieve a sale with lines and allocations."""
        require_permission(actor, Permission.SALES_READ)
        sale = self.repo.get_by_id(sale_id)
        if sale is None:
            raise ResourceNotFoundError("Sale not found.")
        return sale

    def get_sale_allocations(self, actor: ActorContext, sale_id: UUID) -> list[SaleAllocation]:
        """Retrieve all batch/receipt allocations for a sale."""
        require_permission(actor, Permission.SALES_READ)
        if self.repo.get_by_id(sale_id) is None:
            raise ResourceNotFoundError("Sale not found.")
        return self.repo.get_allocations_for_sale(sale_id)

    def update_draft_sale(
        self,
        actor: ActorContext,
        sale_id: UUID,
        data: SaleUpdate,
    ) -> Sale:
        """Update header metadata on a DRAFT sale."""
        require_permission(actor, Permission.SALES_CREATE)
        updates = data.model_dump(exclude_unset=True)

        with transaction_scope(self.db):
            sale = self.repo.get_by_id(sale_id, for_update=True)
            if sale is None:
                raise ResourceNotFoundError("Sale not found.")
            if sale.status != SaleStatus.DRAFT:
                raise ConflictError(
                    f"Only DRAFT sales can be modified (current status: '{sale.status.value}').",
                    code="SALE_NOT_EDITABLE",
                )

            before = _sale_snapshot(sale)
            for field, value in updates.items():
                setattr(sale, field, value)

            if sale.discount_type == DiscountType.NONE and sale.discount_value != Decimal("0"):
                raise DomainValidationError("discount_value must be 0 when discount_type is NONE.")

            self._recalculate_header_totals(sale, total_cogs=Decimal("0.0000"))
            self.db.flush()

            after = _sale_snapshot(sale)
            if before != after:
                self.audit.record_event(
                    action="SALE_UPDATED",
                    entity_type="sale",
                    entity_id=str(sale.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data=before,
                    after_data=after,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
        return sale

    def add_sale_line(
        self,
        actor: ActorContext,
        sale_id: UUID,
        line_data: SaleLineCreate,
    ) -> Sale:
        """Append a medicine line to a DRAFT sale."""
        require_permission(actor, Permission.SALES_CREATE)

        with transaction_scope(self.db):
            _, allow_fractional, _ = self._load_pharmacy_policy()
            sale = self.repo.get_by_id(sale_id, for_update=True)
            if sale is None:
                raise ResourceNotFoundError("Sale not found.")
            if sale.status != SaleStatus.DRAFT:
                raise ConflictError(
                    f"Cannot add lines to sale in status '{sale.status.value}'.",
                    code="SALE_NOT_EDITABLE",
                )

            before = _sale_snapshot(sale)
            line = self._build_line(
                actor=actor,
                line_data=line_data,
                allow_fractional=allow_fractional,
            )
            sale.lines.append(line)
            self._recalculate_header_totals(sale, total_cogs=Decimal("0.0000"))
            self.db.flush()

            self.audit.record_event(
                action="SALE_UPDATED",
                entity_type="sale",
                entity_id=str(sale.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_sale_snapshot(sale),
                reason="Added sale line",
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return sale

    def update_sale_line(
        self,
        actor: ActorContext,
        sale_id: UUID,
        line_id: UUID,
        line_data: SaleLineUpdate,
    ) -> Sale:
        """Update an existing line item on a DRAFT sale."""
        require_permission(actor, Permission.SALES_CREATE)
        updates = line_data.model_dump(exclude_unset=True)

        with transaction_scope(self.db):
            _, allow_fractional, _ = self._load_pharmacy_policy()
            sale = self.repo.get_by_id(sale_id, for_update=True)
            if sale is None:
                raise ResourceNotFoundError("Sale not found.")
            if sale.status != SaleStatus.DRAFT:
                raise ConflictError(
                    f"Cannot edit lines on sale in status '{sale.status.value}'.",
                    code="SALE_NOT_EDITABLE",
                )

            line = self.repo.get_line_by_id(sale.id, line_id)
            if line is None:
                raise ResourceNotFoundError("Sale line not found.")

            before = _sale_snapshot(sale)
            explicit_tax = updates.pop("tax_amount", None)
            updates.pop("batch_override", None)
            clear_override = updates.pop("clear_batch_override", False)

            if line_data.batch_override is not None:
                require_permission(actor, Permission.SALES_OVERRIDE_FEFO)
                line.override_batch_id = line_data.batch_override.batch_id
                line.override_reason = line_data.batch_override.reason
            elif clear_override:
                line.override_batch_id = None
                line.override_reason = None

            for field, value in updates.items():
                setattr(line, field, value)

            self._validate_medicine_for_sale(
                line.medicine_id,
                quantity=line.requested_quantity,
                allow_fractional=allow_fractional,
            )

            tax_to_preserve: Decimal | None = None
            if explicit_tax is not None:
                tax_to_preserve = explicit_tax
                line.is_tax_explicit = True
            elif line.is_tax_explicit:
                tax_to_preserve = line.tax_amount

            amounts = calculate_line_amounts(
                quantity=line.requested_quantity,
                unit_cost=line.unit_price,
                discount_type=line.discount_type,
                discount_value=line.discount_value,
                gst_rate=line.gst_rate,
                explicit_tax_amount=tax_to_preserve,
                tax_mode=line.tax_mode,
            )
            line.tax_amount = amounts.tax_amount
            line.discount_amount = amounts.discount_amount
            line.line_total = amounts.line_total

            self._recalculate_header_totals(sale, total_cogs=Decimal("0.0000"))
            self.db.flush()

            self.audit.record_event(
                action="SALE_UPDATED",
                entity_type="sale",
                entity_id=str(sale.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_sale_snapshot(sale),
                reason=f"Updated sale line {line.id}",
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return sale

    def _build_candidates_from_state(
        self,
        *,
        batches: list[Batch],
        lots_by_batch: dict[UUID, list[tuple[PurchaseLine, Purchase]]],
        virtual_batch_sellable: dict[UUID, Decimal],
        virtual_lot_remaining: dict[UUID, Decimal],
        virtual_batch_unlinked: dict[UUID, Decimal],
    ) -> list[BatchCandidate]:
        candidates: list[BatchCandidate] = []
        for batch in batches:
            lot_candidates = tuple(
                ReceiptLotCandidate(
                    purchase_line_id=pline.id,
                    remaining_quantity=virtual_lot_remaining[pline.id],
                    unit_cost=pline.unit_cost,
                    received_at=_ensure_utc(pur.received_at or pur.created_at),
                    created_at=_ensure_utc(pline.created_at),
                )
                for pline, pur in lots_by_batch.get(batch.id, [])
                if virtual_lot_remaining[pline.id] > Decimal("0")
            )
            candidates.append(
                BatchCandidate(
                    batch_id=batch.id,
                    batch_number=batch.batch_number,
                    expiry_date=batch.expiry_date,
                    received_date=batch.received_date,
                    status=batch.status,
                    sellable_quantity=virtual_batch_sellable[batch.id],
                    lots=lot_candidates,
                    unlinked_sellable_quantity=virtual_batch_unlinked.get(batch.id, Decimal("0")),
                )
            )
        return candidates

    def preview_sale(self, actor: ActorContext, sale_id: UUID) -> SalePreviewResponse:
        """Run a non-mutating FEFO + intra-batch FIFO allocation preview."""
        require_permission(actor, Permission.SALES_READ)
        business_date, allow_fractional, _ = self._load_pharmacy_policy()

        sale = self.repo.get_by_id(sale_id)
        if sale is None:
            raise ResourceNotFoundError("Sale not found.")
        if sale.status != SaleStatus.DRAFT:
            raise ConflictError(
                f"Only DRAFT sales can be previewed (current status: '{sale.status.value}').",
                code="INVALID_SALE_STATUS",
            )
        if not sale.lines:
            raise DomainValidationError("Cannot preview a sale with zero line items.")

        batches_by_med: dict[UUID, list[Batch]] = {}
        lots_by_batch: dict[UUID, list[tuple[PurchaseLine, Purchase]]] = defaultdict(list)
        virtual_batch_sellable: dict[UUID, Decimal] = {}
        virtual_lot_remaining: dict[UUID, Decimal] = {}
        virtual_batch_unlinked: dict[UUID, Decimal] = {}

        for med_id in sorted({line.medicine_id for line in sale.lines}, key=str):
            med_batches = self.batch_repo.list_batches_for_medicine_allocation(
                med_id, for_update=False
            )
            batches_by_med[med_id] = med_batches
            for b in med_batches:
                virtual_batch_sellable[b.id] = b.sellable_quantity
                virtual_batch_unlinked[b.id] = self.ledger.repo.get_unlinked_sellable_balance(b.id)
            for pline, pur in self.batch_repo.get_fifo_receipt_lots(
                [b.id for b in med_batches], for_update=False
            ):
                lots_by_batch[pline.batch_id].append((pline, pur))  # type: ignore[arg-type]
                virtual_lot_remaining[pline.id] = pline.remaining_quantity

        preview_lines: list[SalePreviewLine] = []
        total_cogs = Decimal("0.0000")

        for line in sorted(sale.lines, key=lambda item: (str(item.medicine_id), str(item.id))):
            self._validate_medicine_for_sale(
                line.medicine_id,
                quantity=line.requested_quantity,
                allow_fractional=allow_fractional,
            )
            candidates = self._build_candidates_from_state(
                batches=batches_by_med[line.medicine_id],
                lots_by_batch=lots_by_batch,
                virtual_batch_sellable=virtual_batch_sellable,
                virtual_lot_remaining=virtual_lot_remaining,
                virtual_batch_unlinked=virtual_batch_unlinked,
            )
            slices = allocate_fefo_with_fifo_lots(
                requested_quantity=line.requested_quantity,
                batches=candidates,
                business_date=business_date,
                override_batch_id=line.override_batch_id,
                override_reason=line.override_reason,
            )
            for s in slices:
                virtual_batch_sellable[s.batch_id] -= s.allocated_quantity
                if s.purchase_line_id is not None:
                    virtual_lot_remaining[s.purchase_line_id] -= s.allocated_quantity
                else:
                    virtual_batch_unlinked[s.batch_id] -= s.allocated_quantity
                total_cogs = quantize_money(total_cogs + s.line_cogs)

            preview_lines.append(
                SalePreviewLine(
                    sale_line_id=line.id,
                    medicine_id=line.medicine_id,
                    requested_quantity=line.requested_quantity,
                    allocations=[
                        SalePreviewAllocation(
                            batch_id=s.batch_id,
                            batch_number=s.batch_number,
                            expiry_date=s.expiry_date,
                            purchase_line_id=s.purchase_line_id,
                            allocated_quantity=s.allocated_quantity,
                            unit_cost=s.unit_cost,
                            line_cogs=s.line_cogs,
                            fefo_overridden=s.fefo_overridden,
                            override_reason=s.override_reason,
                        )
                        for s in slices
                    ],
                )
            )

        financials = calculate_sale_financials(
            line_totals=[line.line_total for line in sale.lines],
            line_taxes=[line.tax_amount for line in sale.lines],
            line_discounts=[line.discount_amount for line in sale.lines],
            header_discount_type=sale.discount_type,
            header_discount_value=sale.discount_value,
            total_cogs=total_cogs,
        )
        return SalePreviewResponse(
            sale_id=sale.id,
            sale_reference=sale.sale_reference,
            business_date=business_date,
            gross_sales=sale.gross_sales,
            revenue_excl_tax=financials.revenue_excl_tax,
            tax_amount=financials.tax_amount,
            discount_amount=financials.discount_amount,
            grand_total=financials.grand_total,
            projected_cogs=financials.total_cogs,
            projected_gross_profit=financials.gross_profit,
            lines=preview_lines,
        )

    def post_sale(
        self,
        actor: ActorContext,
        sale_id: UUID,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> Sale:
        """Atomically lock batches/lots, allocate FEFO+FIFO, deduct stock, and post sale."""
        require_permission(actor, Permission.SALES_CREATE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            business_date, allow_fractional, _ = self._load_pharmacy_policy()

            sale = self.repo.get_by_id(sale_id, for_update=True)
            if sale is None:
                raise ResourceNotFoundError("Sale not found.")
            if sale.status != SaleStatus.DRAFT:
                raise ConflictError(
                    f"Sale cannot be posted in status '{sale.status.value}'.",
                    code="INVALID_SALE_STATUS",
                )
            if not sale.lines:
                raise DomainValidationError("Cannot post a sale with zero line items.")

            if any(line.override_batch_id is not None for line in sale.lines):
                require_permission(actor, Permission.SALES_OVERRIDE_FEFO)

            # Deterministic lock ordering by medicine_id prevents multi-item deadlocks on Postgres
            batches_by_med: dict[UUID, list[Batch]] = {}
            batches_by_id: dict[UUID, Batch] = {}
            lots_by_batch: dict[UUID, list[tuple[PurchaseLine, Purchase]]] = defaultdict(list)
            lots_by_id: dict[UUID, PurchaseLine] = {}
            live_batch_unlinked: dict[UUID, Decimal] = {}

            for med_id in sorted({line.medicine_id for line in sale.lines}, key=str):
                self.batch_repo.lock_medicine(med_id)
                med_batches = self.batch_repo.list_batches_for_medicine_allocation(
                    med_id, for_update=True
                )
                batches_by_med[med_id] = med_batches
                for b in med_batches:
                    batches_by_id[b.id] = b
                    live_batch_unlinked[b.id] = self.ledger.repo.get_unlinked_sellable_balance(b.id)
                for pline, pur in self.batch_repo.get_fifo_receipt_lots(
                    [b.id for b in med_batches], for_update=True
                ):
                    lots_by_batch[pline.batch_id].append((pline, pur))  # type: ignore[arg-type]
                    lots_by_id[pline.id] = pline

            total_cogs = Decimal("0.0000")
            sorted_lines = sorted(
                sale.lines, key=lambda item: (str(item.medicine_id), str(item.id))
            )

            for line in sorted_lines:
                self._validate_medicine_for_sale(
                    line.medicine_id,
                    quantity=line.requested_quantity,
                    allow_fractional=allow_fractional,
                )

                live_batch_sellable = {
                    b.id: b.sellable_quantity for b in batches_by_med[line.medicine_id]
                }
                live_lot_remaining = {
                    pline.id: pline.remaining_quantity
                    for b in batches_by_med[line.medicine_id]
                    for pline, _ in lots_by_batch.get(b.id, [])
                }
                candidates = self._build_candidates_from_state(
                    batches=batches_by_med[line.medicine_id],
                    lots_by_batch=lots_by_batch,
                    virtual_batch_sellable=live_batch_sellable,
                    virtual_lot_remaining=live_lot_remaining,
                    virtual_batch_unlinked=live_batch_unlinked,
                )
                slices = allocate_fefo_with_fifo_lots(
                    requested_quantity=line.requested_quantity,
                    batches=candidates,
                    business_date=business_date,
                    override_batch_id=line.override_batch_id,
                    override_reason=line.override_reason,
                )

                batch_deductions: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.000"))
                for s in slices:
                    if s.purchase_line_id is not None:
                        lot = lots_by_id[s.purchase_line_id]
                        lot.remaining_quantity = lot.remaining_quantity - s.allocated_quantity
                    else:
                        live_batch_unlinked[s.batch_id] -= s.allocated_quantity
                    batch_deductions[s.batch_id] += s.allocated_quantity
                    total_cogs = quantize_money(total_cogs + s.line_cogs)

                    line.allocations.append(
                        SaleAllocation(
                            sale_line_id=line.id,
                            batch_id=s.batch_id,
                            purchase_line_id=s.purchase_line_id,
                            allocated_quantity=s.allocated_quantity,
                            unit_cost_reference=(
                                s.unit_cost if s.purchase_line_id is not None else None
                            ),
                            line_cogs=s.line_cogs,
                            fefo_overridden=s.fefo_overridden,
                            override_reason=s.override_reason,
                        )
                    )

                for b_id, qty_to_deduct in batch_deductions.items():
                    batch_obj = batches_by_id[b_id]
                    ledger_entry = self.ledger.record_sale_deduction(
                        batch=batch_obj,
                        quantity=qty_to_deduct,
                        sale_id=sale.id,
                        actor=actor,
                        reason=f"Sale {sale.sale_reference}",
                    )
                    self.audit.record_event(
                        action="STOCK_SOLD",
                        entity_type="stock_ledger",
                        entity_id=str(ledger_entry.id),
                        actor_user_id=actor.user_id,
                        actor_role=actor.role.value,
                        after_data={
                            "sale_id": str(sale.id),
                            "sale_line_id": str(line.id),
                            "batch_id": str(batch_obj.id),
                            "medicine_id": str(line.medicine_id),
                            "quantity_sold": str(qty_to_deduct),
                            "sellable_balance_after": str(batch_obj.sellable_quantity),
                        },
                        request_id=actor.request_id,
                        ip_address=actor.ip_address,
                    )

            self._recalculate_header_totals(sale, total_cogs=total_cogs)
            sale.status = SaleStatus.POSTED
            sale.posted_at = now
            sale.posted_by = actor.user_id
            self.db.flush()

            self.audit.record_event(
                action="SALE_POSTED",
                entity_type="sale",
                entity_id=str(sale.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_sale_snapshot(sale),
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/sales/{sale_id}/post",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=200,
                sale=sale,
            )
        return sale

    def cancel_sale(
        self,
        actor: ActorContext,
        sale_id: UUID,
        *,
        reason: str,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> Sale:
        """Cancel an eligible DRAFT sale without modifying stock."""
        require_permission(actor, Permission.SALES_CREATE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            sale = self.repo.get_by_id(sale_id, for_update=True)
            if sale is None:
                raise ResourceNotFoundError("Sale not found.")
            if sale.status != SaleStatus.DRAFT:
                raise ConflictError(
                    f"Only DRAFT sales can be cancelled (current status: '{sale.status.value}').",
                    code="INVALID_SALE_STATUS",
                )

            before = _sale_snapshot(sale)
            sale.status = SaleStatus.CANCELLED
            sale.cancelled_at = now
            sale.cancelled_by = actor.user_id
            sale.cancel_reason = reason
            self.db.flush()

            self.audit.record_event(
                action="SALE_CANCELLED",
                entity_type="sale",
                entity_id=str(sale.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_sale_snapshot(sale),
                reason=reason,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/sales/{sale_id}/cancel",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=200,
                sale=sale,
            )
        return sale

    def reverse_sale(
        self,
        actor: ActorContext,
        sale_id: UUID,
        *,
        reason: str,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> Sale:
        """Atomically reverse a POSTED sale, restoring batches, receipt lots, and ledger."""
        require_permission(actor, Permission.SALES_REVERSE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            sale = self.repo.get_by_id(sale_id, for_update=True)
            if sale is None:
                raise ResourceNotFoundError("Sale not found.")
            if sale.status != SaleStatus.POSTED:
                raise ConflictError(
                    f"Only POSTED sales can be reversed (current status: '{sale.status.value}').",
                    code="INVALID_SALE_STATUS",
                )
            existing_return = self.db.scalar(
                select(SaleReturn.id).where(SaleReturn.original_sale_id == sale.id).limit(1)
            )
            if existing_return is not None:
                raise ConflictError(
                    "Cannot reverse a sale that already has customer return records.",
                    code="SALE_HAS_RETURNS",
                )

            before = _sale_snapshot(sale)
            all_allocs = [alloc for line in sale.lines for alloc in line.allocations]
            batch_ids = sorted({alloc.batch_id for alloc in all_allocs}, key=str)
            lot_ids = sorted(
                {alloc.purchase_line_id for alloc in all_allocs if alloc.purchase_line_id},
                key=str,
            )

            batches_map: dict[UUID, Batch] = {}
            for b_id in batch_ids:
                batch = self.batch_repo.get_by_id(b_id, for_update=True)
                if batch is not None:
                    batches_map[b_id] = batch

            lots_map: dict[UUID, PurchaseLine] = {}
            for l_id in lot_ids:
                lot = self.db.get(PurchaseLine, l_id)
                if lot is not None:
                    lots_map[l_id] = lot

            batch_restorations: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.000"))
            for alloc in all_allocs:
                batch_restorations[alloc.batch_id] += alloc.allocated_quantity
                if alloc.purchase_line_id and alloc.purchase_line_id in lots_map:
                    lot = lots_map[alloc.purchase_line_id]
                    lot.remaining_quantity = lot.remaining_quantity + alloc.allocated_quantity

            for b_id, qty_restore in batch_restorations.items():
                self.ledger.record_sale_reversal(
                    batch=batches_map[b_id],
                    quantity=qty_restore,
                    sale_id=sale.id,
                    actor=actor,
                    reason=f"Sale reversal {sale.sale_reference}: {reason}",
                )

            sale.status = SaleStatus.REVERSED
            sale.reversed_at = now
            sale.reversed_by = actor.user_id
            sale.reversal_reason = reason
            self.db.flush()

            self.audit.record_event(
                action="SALE_REVERSED",
                entity_type="sale",
                entity_id=str(sale.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_sale_snapshot(sale),
                reason=reason,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/sales/{sale_id}/reverse",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=200,
                sale=sale,
            )
        return sale

    def get_sale_invoice(self, actor: ActorContext, sale_id: UUID) -> SaleInvoiceRead:
        """Build a structured customer invoice payload for a sale."""
        require_permission(actor, Permission.SALES_READ)
        _, _, pharmacy_name = self._load_pharmacy_policy()

        sale = self.repo.get_by_id(sale_id)
        if sale is None:
            raise ResourceNotFoundError("Sale not found.")

        invoice_lines: list[SaleInvoiceLine] = []
        for line in sale.lines:
            med = self.medicine_repo.get_by_id(line.medicine_id)
            batch_numbers: list[str] = []
            for alloc in line.allocations:
                b = self.batch_repo.get_by_id(alloc.batch_id)
                if b is not None and b.batch_number not in batch_numbers:
                    batch_numbers.append(b.batch_number)

            invoice_lines.append(
                SaleInvoiceLine(
                    sale_line_id=line.id,
                    medicine_id=line.medicine_id,
                    medicine_code=med.medicine_code if med else "UNKNOWN",
                    medicine_name=med.name if med else "Unknown Medicine",
                    unit_of_measurement=med.unit_of_measurement if med else "unit",
                    quantity=line.requested_quantity,
                    unit_price=line.unit_price,
                    gst_rate=line.gst_rate,
                    tax_mode=line.tax_mode,
                    tax_amount=line.tax_amount,
                    discount_amount=line.discount_amount,
                    line_total=line.line_total,
                    batches=batch_numbers,
                )
            )

        return SaleInvoiceRead(
            sale_id=sale.id,
            sale_reference=sale.sale_reference,
            sale_date=sale.sale_date,
            status=sale.status,
            pharmacy_name=pharmacy_name,
            customer_name=sale.customer_name,
            customer_phone=sale.customer_phone,
            customer_reference=sale.customer_reference,
            gross_sales=sale.gross_sales,
            subtotal=sale.subtotal,
            revenue_excl_tax=sale.revenue_excl_tax,
            tax_amount=sale.tax_amount,
            discount_amount=sale.discount_amount,
            grand_total=sale.grand_total,
            total_cogs=sale.total_cogs,
            gross_profit=sale.gross_profit,
            posted_at=sale.posted_at,
            lines=invoice_lines,
        )
