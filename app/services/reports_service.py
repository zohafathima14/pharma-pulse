"""Read-only operational monitoring and reporting services."""

import math
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import DomainValidationError
from app.core.permissions import ActorContext, Permission, require_permission
from app.domain.expiry import (
    ExpiryThresholds,
    classify_batch_expiry,
    is_batch_expired,
    resolve_expiry_thresholds,
)
from app.domain.pricing import quantize_money
from app.domain.stock import classify_stock_health
from app.models.batch import Batch
from app.models.enums import (
    BatchStatus,
    ExpiryCategory,
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    PurchaseStatus,
    StockHealthStatus,
)
from app.models.medicine import Medicine
from app.models.purchase import Purchase, PurchaseLine
from app.models.sale import Sale
from app.models.sale_return import SaleReturn, SaleReturnAllocation, SaleReturnLine
from app.models.settings import PharmacySettings
from app.models.stock_adjustment import StockAdjustment
from app.models.stock_ledger import StockLedger
from app.models.supplier_return import SupplierReturn
from app.models.user import User
from app.repositories.pagination import contains_ilike_pattern
from app.schemas.reports import (
    BatchValuationItemRead,
    BucketValuationSummaryRead,
    DashboardSummaryRead,
    ExpiryAlertItemRead,
    ExpiryCategoryCountsRead,
    ExpiryReportResponse,
    ExpiryThresholdsRead,
    InventoryValuationReportRead,
    LowStockMedicineItemRead,
    LowStockReportResponse,
    StockMovementItemRead,
    StockMovementReportResponse,
    ValuationReceiptLotRead,
)

_STOCK_HEALTH_ORDER = {
    StockHealthStatus.OUT_OF_STOCK: 0,
    StockHealthStatus.LOW_STOCK: 1,
    StockHealthStatus.ADEQUATE: 2,
}


def _total_pages(total: int, page_size: int) -> int:
    return max(1, math.ceil(total / page_size)) if total else 0


class ReportsService:
    """Strictly read-only service for expiry, low-stock, dashboard, valuation & movements."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def _load_policy(self) -> tuple[date, ExpiryThresholds, str]:
        cfg = self.db.scalar(select(PharmacySettings).limit(1))
        tz = cfg.timezone if cfg is not None else self.settings.default_pharmacy_timezone
        business_date, thresholds = resolve_expiry_thresholds(cfg, self.settings)
        return business_date, thresholds, tz

    def get_expiry_report(
        self,
        actor: ActorContext,
        *,
        category: ExpiryCategory | None = None,
        medicine_id: UUID | None = None,
        include_safe: bool = True,
        include_zero_stock: bool = False,
        page: int = 1,
        page_size: int = 25,
    ) -> ExpiryReportResponse:
        """Evaluate batch expiry dynamically without mutating inventory or auto-disposing."""
        require_permission(actor, Permission.ALERTS_READ)
        business_date, thresholds, _ = self._load_policy()

        stmt = (
            select(Batch, Medicine)
            .join(Medicine, Batch.medicine_id == Medicine.id)
            .order_by(Batch.expiry_date.asc(), Batch.batch_number.asc(), Batch.id.asc())
        )
        if medicine_id is not None:
            stmt = stmt.where(Batch.medicine_id == medicine_id)

        rows = self.db.execute(stmt).all()

        expired_with_stock = 0
        urgent_count = 0
        warning_count = 0
        upcoming_count = 0
        safe_count = 0
        zero_stock_expired_count = 0

        expired_items: list[ExpiryAlertItemRead] = []
        filtered_items: list[ExpiryAlertItemRead] = []

        for batch, med in rows:
            days_rem, cat = classify_batch_expiry(batch.expiry_date, business_date, thresholds)
            expired_flag = is_batch_expired(batch.expiry_date, business_date)
            total_phys = batch.total_physical_quantity
            has_stock = total_phys > Decimal("0")
            avail_sellable = (
                batch.sellable_quantity
                if (batch.status == BatchStatus.ACTIVE and not expired_flag)
                else Decimal("0.000")
            )

            if cat == ExpiryCategory.CRITICAL:
                if has_stock:
                    expired_with_stock += 1
                else:
                    zero_stock_expired_count += 1
            elif has_stock:
                if cat == ExpiryCategory.URGENT:
                    urgent_count += 1
                elif cat == ExpiryCategory.WARNING:
                    warning_count += 1
                elif cat == ExpiryCategory.UPCOMING:
                    upcoming_count += 1
                else:
                    safe_count += 1

            if not include_zero_stock and not has_stock:
                continue

            item = ExpiryAlertItemRead(
                batch_id=batch.id,
                batch_number=batch.batch_number,
                medicine_id=med.id,
                medicine_code=med.medicine_code,
                medicine_name=med.name,
                unit_of_measurement=med.unit_of_measurement,
                batch_status=batch.status,
                expiry_date=batch.expiry_date,
                days_remaining=days_rem,
                expiry_category=cat,
                is_expired=expired_flag,
                sellable_quantity=batch.sellable_quantity,
                quarantined_quantity=batch.quarantined_quantity,
                blocked_quantity=batch.blocked_quantity,
                total_physical_quantity=total_phys,
                available_sellable_quantity=avail_sellable,
            )

            if cat == ExpiryCategory.CRITICAL:
                expired_items.append(item)
                if category == ExpiryCategory.CRITICAL:
                    filtered_items.append(item)
            elif category is not None:
                if cat == category:
                    filtered_items.append(item)
            elif cat != ExpiryCategory.SAFE or include_safe:
                filtered_items.append(item)

        total = len(filtered_items)
        offset = (page - 1) * page_size
        paged = filtered_items[offset : offset + page_size]

        return ExpiryReportResponse(
            business_date=business_date,
            thresholds=ExpiryThresholdsRead(
                urgent_days=thresholds.urgent_days,
                warning_days=thresholds.warning_days,
                upcoming_days=thresholds.upcoming_days,
            ),
            counts=ExpiryCategoryCountsRead(
                expired_with_stock_count=expired_with_stock,
                urgent_count=urgent_count,
                warning_count=warning_count,
                upcoming_count=upcoming_count,
                safe_count=safe_count,
                zero_stock_expired_count=zero_stock_expired_count,
            ),
            expired_stock=expired_items,
            items=paged,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=_total_pages(total, page_size),
        )

    def _query_medicine_stock_aggregates(
        self,
        *,
        business_date: date,
        include_inactive: bool = False,
        category: str | None = None,
        search: str | None = None,
    ) -> list[LowStockMedicineItemRead]:
        """Compute per-medicine eligible sellable stock via SQL aggregation (no N+1)."""
        agg_sq = (
            select(
                Batch.medicine_id.label("medicine_id"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    Batch.status == BatchStatus.ACTIVE,
                                    Batch.expiry_date >= business_date,
                                ),
                                Batch.sellable_quantity,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("available_sellable"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    Batch.status == BatchStatus.ACTIVE,
                                    Batch.expiry_date >= business_date,
                                    Batch.sellable_quantity > 0,
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("active_sellable_batch_count"),
                func.coalesce(func.sum(Batch.quarantined_quantity), 0).label("quarantined_qty"),
                func.coalesce(func.sum(Batch.blocked_quantity), 0).label("blocked_qty"),
                func.coalesce(
                    func.sum(
                        case(
                            (Batch.expiry_date < business_date, Batch.sellable_quantity),
                            else_=0,
                        )
                    ),
                    0,
                ).label("expired_sellable_qty"),
            )
            .group_by(Batch.medicine_id)
            .subquery()
        )

        stmt = select(
            Medicine,
            func.coalesce(agg_sq.c.available_sellable, 0).label("available_sellable"),
            func.coalesce(agg_sq.c.active_sellable_batch_count, 0).label("active_batch_count"),
            func.coalesce(agg_sq.c.quarantined_qty, 0).label("quarantined_qty"),
            func.coalesce(agg_sq.c.blocked_qty, 0).label("blocked_qty"),
            func.coalesce(agg_sq.c.expired_sellable_qty, 0).label("expired_sellable_qty"),
        ).outerjoin(agg_sq, Medicine.id == agg_sq.c.medicine_id)

        if not include_inactive:
            stmt = stmt.where(Medicine.is_active.is_(True))
        if category and category.strip():
            stmt = stmt.where(func.lower(Medicine.category) == category.strip().lower())
        if search and search.strip():
            pat = contains_ilike_pattern(search)
            stmt = stmt.where(
                or_(
                    Medicine.medicine_code.ilike(pat, escape="\\"),
                    Medicine.name.ilike(pat, escape="\\"),
                    Medicine.generic_name.ilike(pat, escape="\\"),
                )
            )

        rows = self.db.execute(stmt.order_by(Medicine.medicine_code.asc())).all()

        results: list[LowStockMedicineItemRead] = []
        for med, avail_raw, batch_cnt_raw, quar_raw, blk_raw, exp_raw in rows:
            avail = Decimal(str(avail_raw or 0)).quantize(Decimal("0.001"))
            quar = Decimal(str(quar_raw or 0)).quantize(Decimal("0.001"))
            blk = Decimal(str(blk_raw or 0)).quantize(Decimal("0.001"))
            exp_sell = Decimal(str(exp_raw or 0)).quantize(Decimal("0.001"))
            health = classify_stock_health(
                available_sellable_quantity=avail,
                reorder_level=med.reorder_level,
            )
            shortage = max(med.reorder_level - avail, Decimal("0.000"))
            suggested = (
                max(med.target_stock - avail, Decimal("0.000"))
                if med.target_stock is not None
                else None
            )
            results.append(
                LowStockMedicineItemRead(
                    medicine_id=med.id,
                    medicine_code=med.medicine_code,
                    medicine_name=med.name,
                    category=med.category,
                    unit_of_measurement=med.unit_of_measurement,
                    is_active=med.is_active,
                    reorder_level=med.reorder_level,
                    target_stock=med.target_stock,
                    available_sellable_quantity=avail,
                    quarantined_quantity=quar,
                    blocked_quantity=blk,
                    expired_sellable_quantity=exp_sell,
                    active_sellable_batch_count=int(batch_cnt_raw or 0),
                    stock_status=health,
                    shortage_quantity=shortage,
                    suggested_reorder_quantity=suggested,
                )
            )
        return results

    def get_low_stock_report(
        self,
        actor: ActorContext,
        *,
        stock_status: StockHealthStatus | None = None,
        category: str | None = None,
        include_inactive: bool = False,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> LowStockReportResponse:
        """Compute medicine-level low-stock and out-of-stock report on live sellable stock."""
        require_permission(actor, Permission.ALERTS_READ)
        business_date, _, _ = self._load_policy()

        all_items = self._query_medicine_stock_aggregates(
            business_date=business_date,
            include_inactive=include_inactive,
            category=category,
            search=search,
        )

        out_cnt = sum(1 for i in all_items if i.stock_status == StockHealthStatus.OUT_OF_STOCK)
        low_cnt = sum(1 for i in all_items if i.stock_status == StockHealthStatus.LOW_STOCK)
        ok_cnt = sum(1 for i in all_items if i.stock_status == StockHealthStatus.ADEQUATE)

        filtered = (
            [i for i in all_items if i.stock_status == stock_status]
            if stock_status is not None
            else list(all_items)
        )
        filtered.sort(key=lambda i: (_STOCK_HEALTH_ORDER[i.stock_status], i.medicine_code))

        total = len(filtered)
        offset = (page - 1) * page_size
        return LowStockReportResponse(
            business_date=business_date,
            out_of_stock_count=out_cnt,
            low_stock_count=low_cnt,
            adequate_count=ok_cnt,
            items=filtered[offset : offset + page_size],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=_total_pages(total, page_size),
        )

    def get_dashboard_summary(self, actor: ActorContext) -> DashboardSummaryRead:
        """Compute non-mutating operational counts and bucket unit totals for the dashboard."""
        require_permission(actor, Permission.DASHBOARD_READ)
        business_date, thresholds, _ = self._load_policy()
        upcoming_cutoff = business_date + timedelta(days=thresholds.upcoming_days)

        total_active_medicines = int(
            self.db.scalar(select(func.count(Medicine.id)).where(Medicine.is_active.is_(True))) or 0
        )

        phys_expr = Batch.sellable_quantity + Batch.quarantined_quantity + Batch.blocked_quantity
        batch_row = self.db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (and_(Batch.status == BatchStatus.ACTIVE, phys_expr > 0), 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    Batch.status == BatchStatus.ACTIVE,
                                    Batch.expiry_date >= business_date,
                                ),
                                Batch.sellable_quantity,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(func.sum(Batch.quarantined_quantity), 0),
                func.coalesce(func.sum(Batch.blocked_quantity), 0),
                func.coalesce(
                    func.sum(
                        case(
                            (Batch.expiry_date < business_date, Batch.sellable_quantity),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (and_(Batch.expiry_date < business_date, phys_expr > 0), 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    Batch.expiry_date >= business_date,
                                    Batch.expiry_date <= upcoming_cutoff,
                                    phys_expr > 0,
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            )
        ).one()

        med_items = self._query_medicine_stock_aggregates(
            business_date=business_date, include_inactive=False
        )
        low_meds = sum(1 for m in med_items if m.stock_status == StockHealthStatus.LOW_STOCK)
        out_meds = sum(1 for m in med_items if m.stock_status == StockHealthStatus.OUT_OF_STOCK)

        return DashboardSummaryRead(
            business_date=business_date,
            thresholds=ExpiryThresholdsRead(
                urgent_days=thresholds.urgent_days,
                warning_days=thresholds.warning_days,
                upcoming_days=thresholds.upcoming_days,
            ),
            total_active_medicines=total_active_medicines,
            total_active_batches=int(batch_row[0] or 0),
            total_sellable_units=Decimal(str(batch_row[1] or 0)).quantize(Decimal("0.001")),
            total_quarantined_units=Decimal(str(batch_row[2] or 0)).quantize(Decimal("0.001")),
            total_blocked_units=Decimal(str(batch_row[3] or 0)).quantize(Decimal("0.001")),
            expired_sellable_units=Decimal(str(batch_row[4] or 0)).quantize(Decimal("0.001")),
            expired_batch_count=int(batch_row[5] or 0),
            expiring_soon_batch_count=int(batch_row[6] or 0),
            low_stock_medicine_count=low_meds,
            out_of_stock_medicine_count=out_meds,
        )

    @staticmethod
    def _resolve_bucket_provenance(
        *,
        actual_qty: Decimal,
        slices: list[tuple[Decimal, Decimal]],
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Compute (valued_qty, valued_amount, unvalued_qty) for QUARANTINED or BLOCKED.

        When a manual bucket adjustment removes units below provenanced quantities, value is
        computed only if all slices share a single uniform cost; mixed-cost ambiguity is
        reported as unvalued rather than guessing which return slice remained.
        """
        if actual_qty <= Decimal("0"):
            return Decimal("0.000"), Decimal("0.0000"), Decimal("0.000")

        prov_qty = sum((q for q, _ in slices), Decimal("0.000"))
        if prov_qty <= Decimal("0"):
            return Decimal("0.000"), Decimal("0.0000"), actual_qty

        if prov_qty <= actual_qty:
            prov_val = quantize_money(sum((quantize_money(q * c) for q, c in slices), Decimal("0")))
            return prov_qty, prov_val, actual_qty - prov_qty

        distinct_costs = {c for _, c in slices}
        if len(distinct_costs) == 1:
            only_cost = next(iter(distinct_costs))
            return actual_qty, quantize_money(actual_qty * only_cost), Decimal("0.000")

        return Decimal("0.000"), Decimal("0.0000"), actual_qty

    def get_inventory_valuation(
        self,
        actor: ActorContext,
        *,
        medicine_id: UUID | None = None,
        batch_id: UUID | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> InventoryValuationReportRead:
        """Compute receipt-cost valuation per bucket without fabricating unlinked costs."""
        require_permission(actor, Permission.COSTS_READ)
        require_permission(actor, Permission.REPORTS_READ)
        business_date, _, _ = self._load_policy()
        now = datetime.now(UTC)

        phys_expr = Batch.sellable_quantity + Batch.quarantined_quantity + Batch.blocked_quantity
        batch_stmt = (
            select(Batch, Medicine)
            .join(Medicine, Batch.medicine_id == Medicine.id)
            .where(phys_expr > 0)
            .order_by(Medicine.medicine_code.asc(), Batch.expiry_date.asc(), Batch.id.asc())
        )
        if medicine_id is not None:
            batch_stmt = batch_stmt.where(Batch.medicine_id == medicine_id)
        if batch_id is not None:
            batch_stmt = batch_stmt.where(Batch.id == batch_id)

        batch_rows = self.db.execute(batch_stmt).all()
        batch_ids = [b.id for b, _ in batch_rows]

        # Bulk-load remaining receipt lots for SELLABLE valuation
        lots_by_batch: dict[UUID, list[tuple[PurchaseLine, Purchase]]] = defaultdict(list)
        if batch_ids:
            lot_rows = self.db.execute(
                select(PurchaseLine, Purchase)
                .join(Purchase, PurchaseLine.purchase_id == Purchase.id)
                .where(
                    PurchaseLine.batch_id.in_(batch_ids),
                    Purchase.status == PurchaseStatus.RECEIVED,
                    PurchaseLine.remaining_quantity > 0,
                )
                .order_by(
                    Purchase.received_at.asc(),
                    PurchaseLine.created_at.asc(),
                    PurchaseLine.id.asc(),
                )
            ).all()
            for pline, pur in lot_rows:
                if pline.batch_id is not None:
                    lots_by_batch[pline.batch_id].append((pline, pur))

        # Bulk-load return-lot cost provenance for QUARANTINED and DAMAGED->BLOCKED units
        quar_slices_map: dict[UUID, list[tuple[Decimal, Decimal]]] = defaultdict(list)
        blk_slices_map: dict[UUID, list[tuple[Decimal, Decimal]]] = defaultdict(list)

        if batch_ids:
            ret_alloc_rows = self.db.execute(
                select(SaleReturnLine.batch_id, SaleReturnAllocation)
                .join(
                    SaleReturnLine,
                    SaleReturnAllocation.sale_return_line_id == SaleReturnLine.id,
                )
                .where(SaleReturnLine.batch_id.in_(batch_ids))
            ).all()
            for b_id, ret_alloc in ret_alloc_rows:
                if ret_alloc.purchase_line_id is None:
                    continue
                unsettled_q = (
                    ret_alloc.quantity
                    - ret_alloc.restocked_quantity
                    - ret_alloc.damaged_quantity
                    - ret_alloc.disposed_quantity
                )
                if unsettled_q > Decimal("0"):
                    quar_slices_map[b_id].append((unsettled_q, ret_alloc.unit_cost))
                if ret_alloc.damaged_quantity > Decimal("0"):
                    blk_slices_map[b_id].append((ret_alloc.damaged_quantity, ret_alloc.unit_cost))

        all_items: list[BatchValuationItemRead] = []
        tot_s_val_q = Decimal("0.000")
        tot_s_val = Decimal("0.0000")
        tot_s_unval = Decimal("0.000")
        tot_q_val_q = Decimal("0.000")
        tot_q_val = Decimal("0.0000")
        tot_q_unval = Decimal("0.000")
        tot_b_val_q = Decimal("0.000")
        tot_b_val = Decimal("0.0000")
        tot_b_unval = Decimal("0.000")

        for batch, med in batch_rows:
            lot_reads: list[ValuationReceiptLotRead] = []
            sellable_valued_qty = Decimal("0.000")
            sellable_value = Decimal("0.0000")
            for pline, pur in lots_by_batch.get(batch.id, []):
                lv = quantize_money(pline.remaining_quantity * pline.unit_cost)
                sellable_valued_qty += pline.remaining_quantity
                sellable_value += lv
                lot_reads.append(
                    ValuationReceiptLotRead(
                        purchase_id=pur.id,
                        purchase_reference=pur.purchase_reference,
                        purchase_line_id=pline.id,
                        received_at=pur.received_at,
                        remaining_quantity=pline.remaining_quantity,
                        unit_cost=pline.unit_cost,
                        line_value=lv,
                    )
                )
            sellable_value = quantize_money(sellable_value)
            # If batch.sellable_quantity differs from lots (e.g. unlinked surplus adjustment),
            # report unlinked remainder separately rather than estimating costs.
            unvalued_sellable = max(batch.sellable_quantity - sellable_valued_qty, Decimal("0.000"))

            q_val_qty, q_val, q_unval = self._resolve_bucket_provenance(
                actual_qty=batch.quarantined_quantity,
                slices=quar_slices_map.get(batch.id, []),
            )
            b_val_qty, b_val, b_unval = self._resolve_bucket_provenance(
                actual_qty=batch.blocked_quantity,
                slices=blk_slices_map.get(batch.id, []),
            )

            batch_total_val = quantize_money(sellable_value + q_val + b_val)

            tot_s_val_q += sellable_valued_qty
            tot_s_val += sellable_value
            tot_s_unval += unvalued_sellable
            tot_q_val_q += q_val_qty
            tot_q_val += q_val
            tot_q_unval += q_unval
            tot_b_val_q += b_val_qty
            tot_b_val += b_val
            tot_b_unval += b_unval

            all_items.append(
                BatchValuationItemRead(
                    batch_id=batch.id,
                    batch_number=batch.batch_number,
                    medicine_id=med.id,
                    medicine_code=med.medicine_code,
                    medicine_name=med.name,
                    expiry_date=batch.expiry_date,
                    is_expired=is_batch_expired(batch.expiry_date, business_date),
                    sellable_quantity=batch.sellable_quantity,
                    sellable_valued_quantity=sellable_valued_qty,
                    sellable_receipt_value=sellable_value,
                    unvalued_sellable_quantity=unvalued_sellable,
                    quarantined_quantity=batch.quarantined_quantity,
                    quarantined_valued_quantity=q_val_qty,
                    quarantined_provenance_value=q_val,
                    unvalued_quarantined_quantity=q_unval,
                    blocked_quantity=batch.blocked_quantity,
                    blocked_valued_quantity=b_val_qty,
                    blocked_provenance_value=b_val,
                    unvalued_blocked_quantity=b_unval,
                    total_provenance_value=batch_total_val,
                    receipt_lots=lot_reads,
                )
            )

        total = len(all_items)
        offset = (page - 1) * page_size
        tot_valued_qty = tot_s_val_q + tot_q_val_q + tot_b_val_q
        tot_prov_val = quantize_money(tot_s_val + tot_q_val + tot_b_val)
        tot_unval_qty = tot_s_unval + tot_q_unval + tot_b_unval

        return InventoryValuationReportRead(
            generated_at=now,
            business_date=business_date,
            valuation_basis="FIFO_RECEIPT_LOT_COST_OPERATIONAL_ESTIMATE",
            valuation_disclaimer=(
                "Operational receipt-cost report derived from PurchaseLine.unit_cost and "
                "SaleReturnAllocation provenance. Not an audited statutory or GAAP valuation."
            ),
            limitations=[
                "Unlinked positive sellable adjustments (without purchase receipts) carry no unit "
                "cost and are reported under unvalued_sellable_quantity.",
                "Quarantined and damaged-from-return blocked units are valued using originating "
                "SaleReturnAllocation unit costs; manual SELLABLE->BLOCKED transfers do not retain "
                "per-lot cost provenance and appear in unvalued_blocked_quantity.",
                "Values reflect pre-tax/configured PurchaseLine.unit_cost without freight, "
                "rebate allocations, or NRV write-down accounting.",
            ],
            totals=BucketValuationSummaryRead(
                sellable_valued_quantity=tot_s_val_q,
                sellable_receipt_value=quantize_money(tot_s_val),
                unvalued_sellable_quantity=tot_s_unval,
                quarantined_valued_quantity=tot_q_val_q,
                quarantined_provenance_value=quantize_money(tot_q_val),
                unvalued_quarantined_quantity=tot_q_unval,
                blocked_valued_quantity=tot_b_val_q,
                blocked_provenance_value=quantize_money(tot_b_val),
                unvalued_blocked_quantity=tot_b_unval,
                total_valued_quantity=tot_valued_qty,
                total_provenance_value=tot_prov_val,
                total_unvalued_quantity=tot_unval_qty,
            ),
            items=all_items[offset : offset + page_size],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=_total_pages(total, page_size),
        )

    def _bulk_resolve_references(
        self, entries: list[StockLedger]
    ) -> tuple[dict[tuple[LedgerReferenceType, UUID], str], dict[UUID, StockAdjustment]]:
        """Batch-resolve reference document codes and adjustment transfer targets (zero N+1)."""
        pur_ids = {
            e.reference_id for e in entries if e.reference_type == LedgerReferenceType.PURCHASE
        }
        sale_ids = {e.reference_id for e in entries if e.reference_type == LedgerReferenceType.SALE}
        sret_ids = {
            e.reference_id for e in entries if e.reference_type == LedgerReferenceType.SALE_RETURN
        }
        sup_ret_ids = {
            e.reference_id
            for e in entries
            if e.reference_type == LedgerReferenceType.SUPPLIER_RETURN
        }
        adj_ids = {
            e.reference_id for e in entries if e.reference_type == LedgerReferenceType.ADJUSTMENT
        }

        ref_docs: dict[tuple[LedgerReferenceType, UUID], str] = {}
        adjustments_map: dict[UUID, StockAdjustment] = {}

        if pur_ids:
            for pid, pref in self.db.execute(
                select(Purchase.id, Purchase.purchase_reference).where(Purchase.id.in_(pur_ids))
            ).all():
                ref_docs[(LedgerReferenceType.PURCHASE, pid)] = pref
        if sale_ids:
            for sid, sref in self.db.execute(
                select(Sale.id, Sale.sale_reference).where(Sale.id.in_(sale_ids))
            ).all():
                ref_docs[(LedgerReferenceType.SALE, sid)] = sref
        if sret_ids:
            for rid, rref in self.db.execute(
                select(SaleReturn.id, SaleReturn.return_reference).where(
                    SaleReturn.id.in_(sret_ids)
                )
            ).all():
                ref_docs[(LedgerReferenceType.SALE_RETURN, rid)] = rref
        if sup_ret_ids:
            for srid, srref in self.db.execute(
                select(SupplierReturn.id, SupplierReturn.return_reference).where(
                    SupplierReturn.id.in_(sup_ret_ids)
                )
            ).all():
                ref_docs[(LedgerReferenceType.SUPPLIER_RETURN, srid)] = srref
        if adj_ids:
            for adj in self.db.scalars(
                select(StockAdjustment).where(StockAdjustment.id.in_(adj_ids))
            ).all():
                ref_docs[(LedgerReferenceType.ADJUSTMENT, adj.id)] = adj.adjustment_reference
                adjustments_map[adj.id] = adj

        return ref_docs, adjustments_map

    @staticmethod
    def _derive_source_destination(
        entry: StockLedger,
        adjustments_map: dict[UUID, StockAdjustment],
    ) -> tuple[InventoryBucket | None, InventoryBucket | None]:
        """Derive intuitive source_bucket and destination_bucket for a ledger row."""
        if entry.quantity_change < Decimal("0"):
            src: InventoryBucket | None = entry.inventory_bucket
            dst: InventoryBucket | None = None
            if entry.transaction_type == LedgerTransactionType.RETURN_RESTOCK:
                dst = InventoryBucket.SELLABLE
            elif (
                entry.transaction_type == LedgerTransactionType.DAMAGE
                and entry.reference_type == LedgerReferenceType.SALE_RETURN
            ):
                dst = InventoryBucket.BLOCKED
            elif entry.reference_type == LedgerReferenceType.ADJUSTMENT:
                adj = adjustments_map.get(entry.reference_id)
                if adj is not None and adj.target_bucket is not None:
                    dst = adj.target_bucket
            return src, dst

        dst = entry.inventory_bucket
        src = None
        if entry.transaction_type == LedgerTransactionType.RETURN_RESTOCK or (
            entry.transaction_type == LedgerTransactionType.DAMAGE
            and entry.reference_type == LedgerReferenceType.SALE_RETURN
        ):
            src = InventoryBucket.QUARANTINED
        elif entry.reference_type == LedgerReferenceType.ADJUSTMENT:
            adj = adjustments_map.get(entry.reference_id)
            if adj is not None and adj.target_bucket == entry.inventory_bucket:
                src = adj.inventory_bucket
        return src, dst

    def get_stock_movements(
        self,
        actor: ActorContext,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        medicine_id: UUID | None = None,
        batch_id: UUID | None = None,
        transaction_type: LedgerTransactionType | None = None,
        reference_type: LedgerReferenceType | None = None,
        inventory_bucket: InventoryBucket | None = None,
        sort_dir: Literal["asc", "desc"] = "desc",
        page: int = 1,
        page_size: int = 25,
    ) -> StockMovementReportResponse:
        """Query immutable StockLedger movements with deterministic pagination."""
        require_permission(actor, Permission.STOCK_READ)
        if date_from is not None and date_to is not None and date_from > date_to:
            raise DomainValidationError("date_from cannot be later than date_to.")
        _, _, tz_name = self._load_policy()
        tz = ZoneInfo(tz_name)

        base_stmt = (
            select(StockLedger, Medicine, Batch, User.username)
            .join(Medicine, StockLedger.medicine_id == Medicine.id)
            .join(Batch, StockLedger.batch_id == Batch.id)
            .outerjoin(User, StockLedger.performed_by == User.id)
        )
        count_stmt = select(func.count(StockLedger.id))

        filters = []
        if date_from is not None:
            start_utc = datetime.combine(date_from, time.min, tzinfo=tz).astimezone(UTC)
            filters.append(StockLedger.created_at >= start_utc)
        if date_to is not None:
            next_day_utc = datetime.combine(
                date_to + timedelta(days=1), time.min, tzinfo=tz
            ).astimezone(UTC)
            filters.append(StockLedger.created_at < next_day_utc)
        if medicine_id is not None:
            filters.append(StockLedger.medicine_id == medicine_id)
        if batch_id is not None:
            filters.append(StockLedger.batch_id == batch_id)
        if transaction_type is not None:
            filters.append(StockLedger.transaction_type == transaction_type)
        if reference_type is not None:
            filters.append(StockLedger.reference_type == reference_type)
        if inventory_bucket is not None:
            filters.append(StockLedger.inventory_bucket == inventory_bucket)

        for cond in filters:
            base_stmt = base_stmt.where(cond)
            count_stmt = count_stmt.where(cond)

        total = int(self.db.scalar(count_stmt) or 0)
        if sort_dir.lower() == "asc":
            base_stmt = base_stmt.order_by(StockLedger.created_at.asc(), StockLedger.id.asc())
        else:
            base_stmt = base_stmt.order_by(StockLedger.created_at.desc(), StockLedger.id.desc())

        offset = (page - 1) * page_size
        rows = self.db.execute(base_stmt.offset(offset).limit(page_size)).all()
        entries = [row[0] for row in rows]
        ref_docs, adjustments_map = self._bulk_resolve_references(entries)

        items: list[StockMovementItemRead] = []
        for entry, med, batch, actor_username in rows:
            src_bucket, dst_bucket = self._derive_source_destination(entry, adjustments_map)
            ref_doc = ref_docs.get((entry.reference_type, entry.reference_id))
            if ref_doc is None and entry.reference_type == LedgerReferenceType.BATCH_ACTION:
                ref_doc = batch.batch_number

            items.append(
                StockMovementItemRead(
                    ledger_id=entry.id,
                    timestamp=entry.created_at,
                    medicine_id=med.id,
                    medicine_code=med.medicine_code,
                    medicine_name=med.name,
                    batch_id=batch.id,
                    batch_number=batch.batch_number,
                    movement_type=entry.transaction_type,
                    inventory_bucket=entry.inventory_bucket,
                    source_bucket=src_bucket,
                    destination_bucket=dst_bucket,
                    quantity_change=entry.quantity_change,
                    quantity=abs(entry.quantity_change),
                    balance_after=entry.bucket_balance_after,
                    reference_type=entry.reference_type,
                    reference_id=entry.reference_id,
                    reference_document=ref_doc,
                    actor_user_id=entry.performed_by,
                    actor_username=actor_username,
                    reason=entry.reason,
                )
            )

        return StockMovementReportResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=_total_pages(total, page_size),
        )
