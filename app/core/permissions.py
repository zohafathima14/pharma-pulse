"""Role-based access control permissions, actor context, and service guards."""

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from app.core.exceptions import PermissionDeniedError
from app.models.enums import UserRole
from app.schemas.batch import BatchRead, BatchReadPublic
from app.schemas.purchase import (
    PurchaseLineRead,
    PurchaseLineReadPublic,
    PurchaseRead,
    PurchaseReadPublic,
)
from app.schemas.reconciliation import (
    BatchReconciliationOperationalRead,
    BatchReconciliationRead,
    InventoryReconciliationReportOperationalRead,
    InventoryReconciliationReportRead,
)
from app.schemas.sale import (
    SaleAllocationRead,
    SaleAllocationReadPublic,
    SaleInvoiceRead,
    SaleInvoiceReadPublic,
    SalePreviewAllocationPublic,
    SalePreviewLinePublic,
    SalePreviewResponse,
    SalePreviewResponsePublic,
    SaleRead,
    SaleReadPublic,
)
from app.schemas.sale_return import (
    ReturnInspectionSummaryRead,
    ReturnInspectionSummaryReadPublic,
    SaleReturnRead,
    SaleReturnReadPublic,
)
from app.schemas.supplier_return import SupplierReturnRead, SupplierReturnReadPublic

if TYPE_CHECKING:
    from app.models.batch import Batch
    from app.models.purchase import Purchase, PurchaseLine
    from app.models.sale import Sale, SaleAllocation
    from app.models.sale_return import SaleReturn
    from app.models.supplier_return import SupplierReturn


class Permission(StrEnum):
    """Fine-grained authorization permissions enforced in the service layer."""

    DASHBOARD_READ = "dashboard:read"
    MEDICINES_READ = "medicines:read"
    MEDICINES_WRITE = "medicines:write"
    SUPPLIERS_READ = "suppliers:read"
    SUPPLIERS_WRITE = "suppliers:write"
    PURCHASES_READ = "purchases:read"
    PURCHASES_WRITE = "purchases:write"
    BATCHES_READ = "batches:read"
    BATCHES_BLOCK = "batches:block"
    COSTS_READ = "costs:read"
    STOCK_READ = "stock:read"
    STOCK_ADJUST = "stock:adjust"
    SALES_READ = "sales:read"
    SALES_CREATE = "sales:create"
    SALES_OVERRIDE_FEFO = "sales:override_fefo"
    SALES_REVERSE = "sales:reverse"
    RETURNS_READ = "returns:read"
    RETURNS_CREATE = "returns:create"
    RETURNS_APPROVE = "returns:approve"
    ALERTS_READ = "alerts:read"
    REPORTS_READ = "reports:read"
    REPORTS_EXPORT = "reports:export"
    IMPORTS_EXECUTE = "imports:execute"
    RECONCILIATION_RUN = "reconciliation:run"
    AUDIT_READ_FULL = "audit:read_full"
    AUDIT_READ_OPERATIONAL = "audit:read_operational"
    USERS_MANAGE = "users:manage"
    SETTINGS_MANAGE = "settings:manage"


OPERATIONAL_AUDIT_ACTIONS: frozenset[str] = frozenset(
    {
        "MEDICINE_CREATED",
        "MEDICINE_UPDATED",
        "MEDICINE_ACTIVATED",
        "MEDICINE_DEACTIVATED",
        "SUPPLIER_CREATED",
        "SUPPLIER_UPDATED",
        "SUPPLIER_ACTIVATED",
        "SUPPLIER_DEACTIVATED",
        "PURCHASE_CREATED",
        "PURCHASE_UPDATED",
        "PURCHASE_RECEIVED",
        "PURCHASE_CANCELLED",
        "PURCHASE_POSTED",
        "STOCK_RECEIVED",
        "BATCH_CREATED",
        "SALE_CREATED",
        "SALE_UPDATED",
        "SALE_POSTED",
        "SALE_CANCELLED",
        "STOCK_SOLD",
        "SALE_REVERSED",
        "BATCH_BLOCKED",
        "BATCH_UNBLOCKED",
        "STOCK_ADJUSTMENT",
        "WRITE_OFF",
        "FEFO_OVERRIDDEN",
        "RETURN_CREATED",
        "RETURN_INSPECTED",
        "RETURN_RESTOCKED",
        "RETURN_DAMAGED",
        "RETURN_DISPOSED",
        "RETURN_DECISION",
        "SUPPLIER_RETURN_CREATED",
        "DAMAGE",
        "IMPORT_COMMITTED",
        "RECONCILIATION_CHECKED",
        "RECONCILIATION_MISMATCH",
    }
)

_ALL_PERMISSIONS: frozenset[Permission] = frozenset(Permission)

ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.ADMIN: _ALL_PERMISSIONS,
    UserRole.MANAGER: frozenset(
        {
            Permission.DASHBOARD_READ,
            Permission.MEDICINES_READ,
            Permission.MEDICINES_WRITE,
            Permission.SUPPLIERS_READ,
            Permission.SUPPLIERS_WRITE,
            Permission.PURCHASES_READ,
            Permission.PURCHASES_WRITE,
            Permission.BATCHES_READ,
            Permission.BATCHES_BLOCK,
            Permission.COSTS_READ,
            Permission.STOCK_READ,
            Permission.STOCK_ADJUST,
            Permission.SALES_READ,
            Permission.SALES_CREATE,
            Permission.SALES_OVERRIDE_FEFO,
            Permission.SALES_REVERSE,
            Permission.RETURNS_READ,
            Permission.RETURNS_CREATE,
            Permission.RETURNS_APPROVE,
            Permission.ALERTS_READ,
            Permission.REPORTS_READ,
            Permission.REPORTS_EXPORT,
            Permission.IMPORTS_EXECUTE,
            Permission.RECONCILIATION_RUN,
            Permission.AUDIT_READ_OPERATIONAL,
        }
    ),
    UserRole.STAFF: frozenset(
        {
            Permission.DASHBOARD_READ,
            Permission.MEDICINES_READ,
            Permission.SUPPLIERS_READ,
            Permission.PURCHASES_READ,
            Permission.BATCHES_READ,
            Permission.STOCK_READ,
            Permission.SALES_READ,
            Permission.SALES_CREATE,
            Permission.RETURNS_READ,
            Permission.RETURNS_CREATE,
            Permission.ALERTS_READ,
        }
    ),
    UserRole.AUDITOR: frozenset(
        {
            Permission.DASHBOARD_READ,
            Permission.MEDICINES_READ,
            Permission.SUPPLIERS_READ,
            Permission.PURCHASES_READ,
            Permission.BATCHES_READ,
            Permission.COSTS_READ,
            Permission.STOCK_READ,
            Permission.SALES_READ,
            Permission.RETURNS_READ,
            Permission.ALERTS_READ,
            Permission.REPORTS_READ,
            Permission.RECONCILIATION_RUN,
            Permission.AUDIT_READ_FULL,
            Permission.AUDIT_READ_OPERATIONAL,
        }
    ),
}


@dataclass(frozen=True, slots=True)
class ActorContext:
    """Authenticated actor identity and effective permissions propagated into services."""

    user_id: UUID
    username: str
    role: UserRole
    permissions: frozenset[Permission]
    request_id: str
    ip_address: str | None = None

    def has_permission(self, permission: Permission) -> bool:
        """Return True if the actor holds the given permission."""
        return permission in self.permissions


def permissions_for_role(role: UserRole) -> frozenset[Permission]:
    """Resolve the immutable permission set granted to a role."""
    return ROLE_PERMISSIONS[role]


def require_permission(actor: ActorContext, permission: Permission) -> None:
    """Enforce a required permission inside application services (default-deny)."""
    if not actor.has_permission(permission):
        raise PermissionDeniedError(
            f"Role '{actor.role.value}' lacks required permission '{permission.value}'."
        )


def require_any_permission(actor: ActorContext, *permissions: Permission) -> None:
    """Enforce that the actor holds at least one of the specified permissions."""
    if not any(actor.has_permission(perm) for perm in permissions):
        joined = ", ".join(perm.value for perm in permissions)
        raise PermissionDeniedError(
            f"Role '{actor.role.value}' lacks required permissions ({joined})."
        )


def project_batch_for_actor(batch: "Batch", actor: ActorContext) -> BatchRead | BatchReadPublic:
    """Project batch data according to the caller's cost-visibility permission."""
    require_permission(actor, Permission.BATCHES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return BatchRead.model_validate(batch)
    return BatchReadPublic.model_validate(batch)


def project_purchase_for_actor(
    purchase: "Purchase", actor: ActorContext
) -> PurchaseRead | PurchaseReadPublic:
    """Project purchase header and lines according to cost-visibility permission."""
    require_permission(actor, Permission.PURCHASES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return PurchaseRead.model_validate(purchase)
    return PurchaseReadPublic.model_validate(purchase)


def project_purchase_line_for_actor(
    line: "PurchaseLine", actor: ActorContext
) -> PurchaseLineRead | PurchaseLineReadPublic:
    """Project purchase line according to cost-visibility permission."""
    require_permission(actor, Permission.PURCHASES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return PurchaseLineRead.model_validate(line)
    return PurchaseLineReadPublic.model_validate(line)


def project_sale_for_actor(sale: "Sale", actor: ActorContext) -> SaleRead | SaleReadPublic:
    """Project sale header, lines, and allocations according to cost/profit permission."""
    require_permission(actor, Permission.SALES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return SaleRead.model_validate(sale)
    return SaleReadPublic.model_validate(sale)


def project_sale_allocation_for_actor(
    allocation: "SaleAllocation", actor: ActorContext
) -> SaleAllocationRead | SaleAllocationReadPublic:
    """Project sale allocation according to cost-visibility permission."""
    require_permission(actor, Permission.SALES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return SaleAllocationRead.model_validate(allocation)
    return SaleAllocationReadPublic.model_validate(allocation)


def project_sale_preview_for_actor(
    preview: SalePreviewResponse, actor: ActorContext
) -> SalePreviewResponse | SalePreviewResponsePublic:
    """Redact COGS and profit from dry-run sale previews for STAFF."""
    require_permission(actor, Permission.SALES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return preview
    return SalePreviewResponsePublic(
        sale_id=preview.sale_id,
        sale_reference=preview.sale_reference,
        business_date=preview.business_date,
        gross_sales=preview.gross_sales,
        revenue_excl_tax=preview.revenue_excl_tax,
        tax_amount=preview.tax_amount,
        discount_amount=preview.discount_amount,
        grand_total=preview.grand_total,
        lines=[
            SalePreviewLinePublic(
                sale_line_id=line.sale_line_id,
                medicine_id=line.medicine_id,
                requested_quantity=line.requested_quantity,
                allocations=[
                    SalePreviewAllocationPublic(
                        batch_id=alloc.batch_id,
                        batch_number=alloc.batch_number,
                        expiry_date=alloc.expiry_date,
                        allocated_quantity=alloc.allocated_quantity,
                        fefo_overridden=alloc.fefo_overridden,
                        override_reason=alloc.override_reason,
                    )
                    for alloc in line.allocations
                ],
            )
            for line in preview.lines
        ],
    )


def project_sale_invoice_for_actor(
    invoice: SaleInvoiceRead, actor: ActorContext
) -> SaleInvoiceRead | SaleInvoiceReadPublic:
    """Redact COGS and profit from invoice responses for STAFF."""
    require_permission(actor, Permission.SALES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return invoice
    return SaleInvoiceReadPublic.model_validate(invoice.model_dump())


def project_sale_return_for_actor(
    sale_return: "SaleReturn", actor: ActorContext
) -> SaleReturnRead | SaleReturnReadPublic:
    """Project customer sale return, redacting COGS reversal for STAFF."""
    require_permission(actor, Permission.RETURNS_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return SaleReturnRead.model_validate(sale_return)
    return SaleReturnReadPublic.model_validate(sale_return)


def project_return_inspection_summary_for_actor(
    summary: ReturnInspectionSummaryRead, actor: ActorContext
) -> ReturnInspectionSummaryRead | ReturnInspectionSummaryReadPublic:
    """Project return inspection summary, redacting COGS reversal for STAFF."""
    require_permission(actor, Permission.RETURNS_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return summary
    return ReturnInspectionSummaryReadPublic(
        sale_return=SaleReturnReadPublic.model_validate(summary.sale_return.model_dump()),
        inspections=summary.inspections,
    )


def project_supplier_return_for_actor(
    supplier_return: "SupplierReturn", actor: ActorContext
) -> SupplierReturnRead | SupplierReturnReadPublic:
    """Project supplier purchase return, omitting cost/credit values for STAFF."""
    require_permission(actor, Permission.PURCHASES_READ)
    if actor.has_permission(Permission.COSTS_READ):
        return SupplierReturnRead.model_validate(supplier_return)
    return SupplierReturnReadPublic.model_validate(supplier_return)


def project_reconciliation_report_for_actor(
    report: InventoryReconciliationReportRead, actor: ActorContext
) -> InventoryReconciliationReportRead | InventoryReconciliationReportOperationalRead:
    """Project full report for ADMIN/AUDITOR or operational report for MANAGER."""
    require_permission(actor, Permission.RECONCILIATION_RUN)
    if actor.has_permission(Permission.AUDIT_READ_FULL):
        return report
    return InventoryReconciliationReportOperationalRead(
        generated_at=report.generated_at,
        business_date=report.business_date,
        status=report.status,
        total_batches_checked=report.total_batches_checked,
        discrepancy_count=report.discrepancy_count,
        batches=[
            BatchReconciliationOperationalRead.model_validate(b.model_dump())
            for b in report.batches
        ],
        discrepancies=report.discrepancies,
    )


def project_batch_reconciliation_for_actor(
    batch_report: BatchReconciliationRead, actor: ActorContext
) -> BatchReconciliationRead | BatchReconciliationOperationalRead:
    """Project full batch reconciliation for ADMIN/AUDITOR or operational view for MANAGER."""
    require_permission(actor, Permission.RECONCILIATION_RUN)
    if actor.has_permission(Permission.AUDIT_READ_FULL):
        return batch_report
    return BatchReconciliationOperationalRead.model_validate(batch_report.model_dump())
