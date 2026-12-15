import type { BatchRead, MedicineRead, SupplierRead } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import { Drawer, MaterialIcon, StatusBadge } from '../../components/ui';
import { formatInr, formatQuantity } from '../../utils/currency';
import { formatCalendarDate, formatDateTime } from '../../utils/date';
import { BATCH_STATUS_META, getExpiryIndicator } from './inventoryHelpers';

export interface BatchDetailDrawerProps {
  batch: BatchRead | null;
  medicine: MedicineRead | null;
  supplier: SupplierRead | null;
  businessDate: string;
  urgentDays?: number;
  warningDays?: number;
  onClose: () => void;
  onAdjustBatch?: (batch: BatchRead) => void;
}

export function BatchDetailDrawer({
  batch,
  medicine,
  supplier,
  businessDate,
  urgentDays = 7,
  warningDays = 30,
  onClose,
  onAdjustBatch,
}: BatchDetailDrawerProps) {
  const { hasPermission } = useAuth();
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);

  if (!batch) {
    return null;
  }

  const expiryInfo = getExpiryIndicator(
    batch.expiry_date,
    businessDate,
    urgentDays,
    warningDays,
  );
  const statusMeta = BATCH_STATUS_META[batch.status];
  const unitLabel = medicine?.unit_of_measurement ? ` ${medicine.unit_of_measurement}` : '';
  const totalPhysical =
    Number(batch.sellable_quantity) +
    Number(batch.quarantined_quantity) +
    Number(batch.blocked_quantity);

  return (
    <Drawer
      open={Boolean(batch)}
      onClose={onClose}
      eyebrow={batch.batch_number}
      title={medicine?.name ?? 'Medicine Batch'}
      subtitle={
        medicine
          ? [medicine.medicine_code, medicine.generic_name, medicine.strength]
              .filter(Boolean)
              .join(' • ')
          : batch.medicine_id
      }
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md transition-colors duration-state-change"
          >
            Close
          </button>
          {onAdjustBatch && (
            <RoleGuard allOf={[PERMISSIONS.STOCK_ADJUST]}>
              <button
                type="button"
                onClick={() => onAdjustBatch(batch)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md transition-colors duration-state-change"
              >
                <MaterialIcon name="tune" size={18} />
                <span>Adjust Stock</span>
              </button>
            </RoleGuard>
          )}
        </div>
      }
    >
      {/* Medicine Summary */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Medicine Information
        </h3>
        <dl className="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Code</dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
              {medicine?.medicine_code ?? '—'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Generic Name</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {medicine?.generic_name || '—'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Dosage Form</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {medicine?.dosage_form || '—'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Strength &amp; Unit
            </dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {[medicine?.strength, medicine?.unit_of_measurement].filter(Boolean).join(' • ') ||
                '—'}
            </dd>
          </div>
        </dl>
      </section>

      {/* Batch & Supplier Details */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Batch Information
        </h3>
        <dl className="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Supplier</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {supplier?.name ?? (batch.supplier_id ? 'Unknown supplier' : 'Unassigned')}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Batch Status</dt>
            <dd className="mt-1">
              <StatusBadge tone={statusMeta.tone} withDot>
                {statusMeta.label}
              </StatusBadge>
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Manufacturing Date
            </dt>
            <dd className="font-body text-body-md text-light-on-surface tabular-nums mt-0.5">
              {formatCalendarDate(batch.manufacturing_date)}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Expiry Date</dt>
            <dd className="mt-0.5 flex flex-wrap items-center gap-1.5">
              <span className={`font-body text-body-md tabular-nums ${expiryInfo.dateClass}`}>
                {formatCalendarDate(batch.expiry_date)}
              </span>
              {expiryInfo.label && (
                <StatusBadge tone={expiryInfo.tone}>{expiryInfo.label}</StatusBadge>
              )}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Received Date
            </dt>
            <dd className="font-body text-body-md text-light-on-surface tabular-nums mt-0.5">
              {formatCalendarDate(batch.received_date)}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Last Updated</dt>
            <dd className="font-body text-body-sm text-light-on-surface-variant tabular-nums mt-0.5">
              {formatDateTime(batch.updated_at)}
            </dd>
          </div>
          {batch.block_reason && (
            <div className="col-span-2 pt-2 border-t border-light-outline-variant">
              <dt className="font-label text-label-sm text-error">Block Reason</dt>
              <dd className="font-body text-body-sm text-on-error-container mt-0.5">
                {batch.block_reason}
              </dd>
            </div>
          )}
        </dl>
      </section>

      {/* Stock Buckets Breakdown */}
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Stock Breakdown
          </h3>
          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
            Total Physical: {formatQuantity(totalPhysical)}
            {unitLabel}
          </span>
        </div>
        <div className="grid grid-cols-3 gap-3">
          <div className="p-3 rounded-md bg-success-container text-on-success-container text-center">
            <span className="font-label text-label-sm block">Sellable</span>
            <span className="font-headline text-headline-md tabular-nums block mt-0.5">
              {formatQuantity(batch.sellable_quantity)}
            </span>
          </div>
          <div className="p-3 rounded-md bg-warning-container text-on-warning-container text-center">
            <span className="font-label text-label-sm block">Quarantined</span>
            <span className="font-headline text-headline-md tabular-nums block mt-0.5">
              {formatQuantity(batch.quarantined_quantity)}
            </span>
          </div>
          <div className="p-3 rounded-md bg-error-container text-on-error-container text-center">
            <span className="font-label text-label-sm block">Blocked</span>
            <span className="font-headline text-headline-md tabular-nums block mt-0.5">
              {formatQuantity(batch.blocked_quantity)}
            </span>
          </div>
        </div>
      </section>

      {/* Pricing & Cost Details */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Pricing &amp; Cost Reference
        </h3>
        <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-2">
          <div className="flex items-center justify-between gap-3">
            <span className="font-label text-label-sm text-light-on-surface-variant">
              Unit Selling Price
            </span>
            <span className="font-body text-body-md text-light-on-surface tabular-nums">
              {batch.selling_price ? formatInr(batch.selling_price) : 'Not configured'}
            </span>
          </div>
          {canReadCosts ? (
            <div className="flex items-center justify-between gap-3">
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Purchase Cost Reference
              </span>
              <span className="font-body text-body-md text-light-on-surface tabular-nums">
                {batch.purchase_cost_reference
                  ? formatInr(batch.purchase_cost_reference)
                  : 'Not recorded'}
              </span>
            </div>
          ) : (
            <p className="font-body text-body-sm text-light-on-surface-variant pt-1 border-t border-light-outline-variant">
              Purchase cost reference is restricted to authorized roles.
            </p>
          )}
        </div>
      </section>
    </Drawer>
  );
}
