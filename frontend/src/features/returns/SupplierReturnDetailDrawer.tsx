import type {
  BatchRead,
  MedicineRead,
  PurchaseRead,
  SupplierRead,
  SupplierReturnRead,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import { Drawer, StatusBadge } from '../../components/ui';
import { formatInr, formatQuantity } from '../../utils/currency';
import { formatCalendarDate, formatDateTime } from '../../utils/date';

export interface SupplierReturnDetailDrawerProps {
  supplierReturn: SupplierReturnRead | null;
  purchaseMap: Record<string, PurchaseRead>;
  supplierMap: Record<string, SupplierRead>;
  medicineMap: Record<string, MedicineRead>;
  batchMap: Record<string, BatchRead>;
  onClose: () => void;
}

export function SupplierReturnDetailDrawer({
  supplierReturn,
  purchaseMap,
  supplierMap,
  medicineMap,
  batchMap,
  onClose,
}: SupplierReturnDetailDrawerProps) {
  const { hasPermission } = useAuth();
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);

  if (!supplierReturn) {
    return null;
  }

  const purchase = purchaseMap[supplierReturn.purchase_id];
  const supplierName = supplierMap[supplierReturn.supplier_id]?.name ?? 'Supplier';
  const hasFinancials =
    canReadCosts && supplierReturn.total_return_value !== undefined;

  return (
    <Drawer
      open={Boolean(supplierReturn)}
      onClose={onClose}
      eyebrow={supplierReturn.return_reference}
      title={supplierName}
      subtitle={`Return Date: ${formatCalendarDate(supplierReturn.return_date)}`}
      maxWidthClass="max-w-xl"
      footer={
        <button
          type="button"
          onClick={onClose}
          className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md"
        >
          Close
        </button>
      }
    >
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Supplier Return Details
          </h3>
          <StatusBadge tone="primary" withDot>
            {supplierReturn.status}
          </StatusBadge>
        </div>

        <dl className="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Purchase Ref
            </dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
              {purchase?.purchase_reference ?? supplierReturn.purchase_id.slice(0, 8)}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Posted At</dt>
            <dd className="font-body text-body-sm text-light-on-surface-variant tabular-nums mt-0.5">
              {formatDateTime(supplierReturn.created_at)}
            </dd>
          </div>
          <div className="col-span-2">
            <dt className="font-label text-label-sm text-light-on-surface-variant">Reason</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {supplierReturn.return_reason}
            </dd>
          </div>
        </dl>
      </section>

      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Return Credit Valuation
        </h3>
        {hasFinancials ? (
          <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-1.5">
            <div className="flex justify-between text-body-sm">
              <span className="text-light-on-surface-variant">Subtotal</span>
              <span className="tabular-nums text-light-on-surface">
                {formatInr(supplierReturn.subtotal_amount)}
              </span>
            </div>
            <div className="flex justify-between text-body-sm">
              <span className="text-light-on-surface-variant">Discount</span>
              <span className="tabular-nums text-light-on-surface">
                -{formatInr(supplierReturn.discount_amount)}
              </span>
            </div>
            <div className="flex justify-between text-body-sm">
              <span className="text-light-on-surface-variant">Tax</span>
              <span className="tabular-nums text-light-on-surface">
                {formatInr(supplierReturn.tax_amount)}
              </span>
            </div>
            <div className="flex justify-between pt-2 border-t border-light-outline-variant font-title text-title-md">
              <span>Total Return Value</span>
              <span className="tabular-nums text-light-primary">
                {formatInr(supplierReturn.total_return_value)}
              </span>
            </div>
          </div>
        ) : (
          <p className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant font-body text-body-sm text-light-on-surface-variant">
            Supplier return credit values are restricted for your role.
          </p>
        )}
      </section>

      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Returned Lines ({supplierReturn.lines.length})
        </h3>
        <div className="space-y-2.5">
          {supplierReturn.lines.map((line) => {
            const med = medicineMap[line.medicine_id];
            const batch = batchMap[line.batch_id];
            return (
              <div
                key={line.id}
                className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-title text-title-md text-light-on-surface">
                      {med?.name ?? 'Medicine'}
                    </p>
                    <p className="font-mono text-mono-md text-light-on-surface-variant">
                      Batch: {batch?.batch_number ?? line.batch_id.slice(0, 8)}
                    </p>
                  </div>
                  {canReadCosts && line.line_total !== undefined && (
                    <span className="font-label text-label-md text-light-on-surface tabular-nums">
                      {formatInr(line.line_total)}
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap gap-x-5 gap-y-1 text-body-sm text-light-on-surface-variant tabular-nums">
                  <span>Returned Qty: {formatQuantity(line.returned_quantity)}</span>
                  {canReadCosts && line.unit_cost !== undefined && (
                    <span>Unit Cost: {formatInr(line.unit_cost)}</span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </Drawer>
  );
}
