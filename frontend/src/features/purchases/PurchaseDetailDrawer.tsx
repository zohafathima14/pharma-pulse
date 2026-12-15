import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { createIdempotencyKey } from '../../api/client';
import { purchasesApi } from '../../api/endpoints/purchases';
import { isApiError } from '../../api/errors';
import type { MedicineRead, PurchaseRead, SupplierRead } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import {
  Drawer,
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  StatusBadge,
  useToast,
} from '../../components/ui';
import { formatInr, formatQuantity } from '../../utils/currency';
import { formatCalendarDate, formatDateTime } from '../../utils/date';
import { PURCHASE_STATUS_META } from './purchaseHelpers';

export interface PurchaseDetailDrawerProps {
  purchase: PurchaseRead | null;
  medicineMap: Record<string, MedicineRead>;
  supplierMap: Record<string, SupplierRead>;
  onClose: () => void;
  onEditDraft: (purchase: PurchaseRead) => void;
  onUpdated: (purchase: PurchaseRead) => void;
}

export function PurchaseDetailDrawer({
  purchase,
  medicineMap,
  supplierMap,
  onClose,
  onEditDraft,
  onUpdated,
}: PurchaseDetailDrawerProps) {
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);

  const [actionMode, setActionMode] = useState<'none' | 'receive' | 'cancel'>('none');
  const [cancelReason, setCancelReason] = useState('');
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState('');

  useEffect(() => {
    setActionMode('none');
    setCancelReason('');
    setActionError(null);
    setSubmitting(false);
    setIdempotencyKey('');
  }, [purchase?.id, purchase?.status]);

  if (!purchase) {
    return null;
  }

  const statusMeta = PURCHASE_STATUS_META[purchase.status];
  const supplierName =
    (typeof purchase.supplier_snapshot?.name === 'string' &&
      purchase.supplier_snapshot.name) ||
    supplierMap[purchase.supplier_id]?.name ||
    'Supplier';
  const hasFinancials = canReadCosts && purchase.total_amount !== undefined;

  async function handleReceive() {
    if (!purchase) return;
    setSubmitting(true);
    setActionError(null);
    try {
      const updated = await purchasesApi.receive(purchase.id, idempotencyKey);
      showToast({
        title: `Purchase ${updated.purchase_reference} received into sellable stock`,
        variant: 'success',
      });
      setActionMode('none');
      onUpdated(updated);
    } catch (err) {
      setActionError(isApiError(err) ? err.message : 'Failed to receive purchase.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCancel() {
    if (!purchase) return;
    if (cancelReason.trim().length < 3) {
      setActionError('Cancellation reason must be at least 3 characters.');
      return;
    }
    setSubmitting(true);
    setActionError(null);
    try {
      const updated = await purchasesApi.cancel(
        purchase.id,
        cancelReason.trim(),
        idempotencyKey,
      );
      showToast({
        title: `Draft purchase ${updated.purchase_reference} cancelled`,
        variant: 'info',
      });
      setActionMode('none');
      onUpdated(updated);
    } catch (err) {
      setActionError(isApiError(err) ? err.message : 'Failed to cancel draft purchase.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Drawer
      open={Boolean(purchase)}
      onClose={() => {
        if (!submitting) onClose();
      }}
      eyebrow={purchase.purchase_reference}
      title={supplierName}
      subtitle={`Invoice ${purchase.invoice_reference} • ${formatCalendarDate(purchase.purchase_date)}`}
      maxWidthClass="max-w-2xl"
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md"
          >
            Close
          </button>

          <div className="flex flex-wrap items-center gap-2">
            {purchase.status === 'RECEIVED' && (
              <RoleGuard allOf={[PERMISSIONS.BATCHES_READ]}>
                <Link
                  to="/inventory"
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-turquoise hover:bg-teal-tint font-label text-label-md"
                >
                  <MaterialIcon name="inventory_2" size={16} />
                  <span>View Inventory</span>
                </Link>
              </RoleGuard>
            )}

            {purchase.status === 'DRAFT' && (
              <RoleGuard allOf={[PERMISSIONS.PURCHASES_WRITE]}>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => onEditDraft(purchase)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md"
                >
                  <MaterialIcon name="edit" size={16} />
                  <span>Edit Draft</span>
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => {
                    setActionError(null);
                    setIdempotencyKey(createIdempotencyKey());
                    setActionMode('cancel');
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-error text-error hover:bg-error-container font-label text-label-md"
                >
                  <span>Cancel Draft</span>
                </button>
                <button
                  type="button"
                  disabled={submitting || purchase.lines.length === 0}
                  onClick={() => {
                    setActionError(null);
                    setIdempotencyKey(createIdempotencyKey());
                    setActionMode('receive');
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md disabled:opacity-50"
                >
                  <MaterialIcon name="inventory" size={16} />
                  <span>Receive Stock</span>
                </button>
              </RoleGuard>
            )}
          </div>
        </div>
      }
    >
      {/* Inline Receive / Cancel Confirmation Card */}
      {actionMode === 'receive' && (
        <div className="p-4 rounded-md bg-warning-container text-on-warning-container border border-light-outline-variant space-y-3">
          <div className="flex items-start gap-2.5">
            <MaterialIcon name="inventory" size={20} className="shrink-0 mt-0.5" />
            <div>
              <p className="font-title text-title-md">Confirm Atomic Stock Intake</p>
              <p className="font-body text-body-sm mt-0.5">
                Receiving {purchase.purchase_reference} creates/updates batches, increases
                sellable inventory across {purchase.lines.length} line(s), and marks this
                purchase as RECEIVED. This cannot be undone.
              </p>
            </div>
          </div>
          {actionError && (
            <p role="alert" className="font-body text-body-sm text-error font-semibold">
              {actionError}
            </p>
          )}
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => setActionMode('none')}
              className="px-3 py-1.5 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface font-label text-label-md"
            >
              Back
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={handleReceive}
              className="px-4 py-1.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md disabled:opacity-50"
            >
              {submitting ? 'Receiving...' : 'Confirm Receive'}
            </button>
          </div>
        </div>
      )}

      {actionMode === 'cancel' && (
        <div className="p-4 rounded-md bg-error-container text-on-error-container border border-light-outline-variant space-y-3">
          <p className="font-title text-title-md">Cancel Draft Purchase</p>
          <FormField id="cancel-purchase-reason" label="Cancellation Reason" required error={actionError ?? undefined}>
            <input
              id="cancel-purchase-reason"
              type="text"
              placeholder="e.g., Supplier revised invoice or duplicate draft"
              value={cancelReason}
              onChange={(e) => {
                setCancelReason(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={actionError ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => setActionMode('none')}
              className="px-3 py-1.5 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface font-label text-label-md"
            >
              Back
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={handleCancel}
              className="px-4 py-1.5 rounded-md bg-error text-on-error font-label text-label-md disabled:opacity-50"
            >
              {submitting ? 'Cancelling...' : 'Confirm Cancel'}
            </button>
          </div>
        </div>
      )}

      {/* Header Metadata */}
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Purchase Details
          </h3>
          <StatusBadge tone={statusMeta.tone} withDot>
            {statusMeta.label}
          </StatusBadge>
        </div>
        <dl className="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Supplier</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">{supplierName}</dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Invoice Reference
            </dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
              {purchase.invoice_reference}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Purchase Date
            </dt>
            <dd className="font-body text-body-md text-light-on-surface tabular-nums mt-0.5">
              {formatCalendarDate(purchase.purchase_date)}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              {purchase.received_at ? 'Received At' : 'Created At'}
            </dt>
            <dd className="font-body text-body-sm text-light-on-surface-variant tabular-nums mt-0.5">
              {formatDateTime(purchase.received_at ?? purchase.created_at)}
            </dd>
          </div>
          {purchase.notes && (
            <div className="col-span-2">
              <dt className="font-label text-label-sm text-light-on-surface-variant">Notes</dt>
              <dd className="font-body text-body-sm text-light-on-surface mt-0.5">
                {purchase.notes}
              </dd>
            </div>
          )}
          {purchase.cancel_reason && (
            <div className="col-span-2">
              <dt className="font-label text-label-sm text-error">Cancellation Reason</dt>
              <dd className="font-body text-body-sm text-on-error-container mt-0.5">
                {purchase.cancel_reason}
              </dd>
            </div>
          )}
        </dl>
      </section>

      {/* Financial Summary (Hidden / Redacted for STAFF) */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Financial Summary
        </h3>
        {hasFinancials ? (
          <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-1.5">
            <div className="flex justify-between text-body-sm">
              <span className="text-light-on-surface-variant">Subtotal</span>
              <span className="tabular-nums text-light-on-surface">{formatInr(purchase.subtotal)}</span>
            </div>
            <div className="flex justify-between text-body-sm">
              <span className="text-light-on-surface-variant">Discount</span>
              <span className="tabular-nums text-light-on-surface">
                -{formatInr(purchase.discount_amount)}
              </span>
            </div>
            <div className="flex justify-between text-body-sm">
              <span className="text-light-on-surface-variant">Tax (GST)</span>
              <span className="tabular-nums text-light-on-surface">{formatInr(purchase.tax_amount)}</span>
            </div>
            <div className="flex justify-between pt-2 border-t border-light-outline-variant font-title text-title-md">
              <span>Total Amount</span>
              <span className="tabular-nums text-light-primary">{formatInr(purchase.total_amount)}</span>
            </div>
          </div>
        ) : (
          <p className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant font-body text-body-sm text-light-on-surface-variant">
            Purchase costs and financial totals are restricted for your role.
          </p>
        )}
      </section>

      {/* Line Items */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Purchase Lines ({purchase.lines.length})
        </h3>
        {purchase.lines.length === 0 ? (
          <p className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant font-body text-body-sm text-light-on-surface-variant">
            No lines added to this draft yet.
          </p>
        ) : (
          <div className="space-y-2.5">
            {purchase.lines.map((line) => {
              const med = medicineMap[line.medicine_id];
              return (
                <div
                  key={line.id}
                  className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-2"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="font-title text-title-md text-light-on-surface">
                        {med?.name ?? 'Medicine'}
                      </p>
                      <p className="font-mono text-mono-md text-light-on-surface-variant">
                        {med?.medicine_code ?? line.medicine_id.slice(0, 8)} • Batch:{' '}
                        {line.batch_number}
                      </p>
                    </div>
                    {canReadCosts && line.line_total !== undefined && (
                      <span className="font-label text-label-md text-light-on-surface tabular-nums">
                        {formatInr(line.line_total)}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-body-sm text-light-on-surface-variant tabular-nums">
                    <span>Expiry: {formatCalendarDate(line.expiry_date)}</span>
                    <span>Ordered: {formatQuantity(line.ordered_quantity)}</span>
                    <span>Received: {formatQuantity(line.received_quantity)}</span>
                    {canReadCosts && line.unit_cost !== undefined && (
                      <span>Unit Cost: {formatInr(line.unit_cost)}</span>
                    )}
                    {canReadCosts && line.gst_rate !== undefined && (
                      <span>GST: {line.gst_rate}%</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </Drawer>
  );
}
