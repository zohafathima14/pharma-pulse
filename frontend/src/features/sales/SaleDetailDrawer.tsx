import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { createIdempotencyKey } from '../../api/client';
import { salesApi } from '../../api/endpoints/sales';
import { isApiError } from '../../api/errors';
import type {
  BatchRead,
  MedicineRead,
  SaleInvoiceRead,
  SalePreviewResponse,
  SaleRead,
} from '../../api/types';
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
import { SALE_STATUS_META } from './saleHelpers';

export interface SaleDetailDrawerProps {
  sale: SaleRead | null;
  medicineMap: Record<string, MedicineRead>;
  batchMap: Record<string, BatchRead>;
  initialPreview?: SalePreviewResponse | null;
  initialPreviewError?: string | null;
  onClose: () => void;
  onEditDraft: (sale: SaleRead) => void;
  onUpdated: (sale: SaleRead) => void;
}

export function SaleDetailDrawer({
  sale,
  medicineMap,
  batchMap,
  initialPreview = null,
  initialPreviewError = null,
  onClose,
  onEditDraft,
  onUpdated,
}: SaleDetailDrawerProps) {
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);

  const [preview, setPreview] = useState<SalePreviewResponse | null>(initialPreview);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(initialPreviewError);

  const [invoice, setInvoice] = useState<SaleInvoiceRead | null>(null);
  const [invoiceLoading, setInvoiceLoading] = useState(false);

  const [actionMode, setActionMode] = useState<'none' | 'post' | 'cancel' | 'reverse'>('none');
  const [reasonInput, setReasonInput] = useState('');
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState('');

  useEffect(() => {
    setActionMode('none');
    setReasonInput('');
    setActionError(null);
    setSubmitting(false);
    setIdempotencyKey('');
    setInvoice(null);
    setPreview(initialPreview);
    setPreviewError(initialPreviewError);
  }, [sale?.id, sale?.status, initialPreview, initialPreviewError]);

  // Automatically fetch invoice when viewing a POSTED or REVERSED sale so invoice & batch refs are ready.
  useEffect(() => {
    if (!sale || (sale.status !== 'POSTED' && sale.status !== 'REVERSED')) return;
    const controller = new AbortController();
    setInvoiceLoading(true);
    salesApi
      .getInvoice(sale.id, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setInvoice(res);
      })
      .catch(() => {
        // Non-fatal: raw sale & allocations remain visible.
      })
      .finally(() => {
        if (!controller.signal.aborted) setInvoiceLoading(false);
      });
    return () => controller.abort();
  }, [sale?.id, sale?.status]);

  if (!sale) {
    return null;
  }

  const statusMeta = SALE_STATUS_META[sale.status];
  const hasCogsProfit =
    canReadCosts && sale.total_cogs !== undefined && sale.gross_profit !== undefined;

  async function handleRunPreview() {
    if (!sale) return;
    setPreviewLoading(true);
    setPreviewError(null);
    try {
      const res = await salesApi.preview(sale.id);
      setPreview(res);
    } catch (err) {
      setPreview(null);
      setPreviewError(
        isApiError(err) ? err.message : 'Unable to preview FEFO stock allocation.',
      );
    } finally {
      setPreviewLoading(false);
    }
  }

  async function handlePostSale() {
    if (!sale) return;
    setSubmitting(true);
    setActionError(null);
    try {
      const updated = await salesApi.postSale(sale.id, idempotencyKey);
      showToast({
        title: `Sale ${updated.sale_reference} posted with FEFO allocation`,
        variant: 'success',
      });
      setActionMode('none');
      setPreview(null);
      onUpdated(updated);
    } catch (err) {
      setActionError(isApiError(err) ? err.message : 'Failed to post sale.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReasonAction(kind: 'cancel' | 'reverse') {
    if (!sale) return;
    if (reasonInput.trim().length < 3) {
      setActionError('Reason must be at least 3 characters.');
      return;
    }
    setSubmitting(true);
    setActionError(null);
    try {
      const updated =
        kind === 'cancel'
          ? await salesApi.cancel(sale.id, reasonInput.trim(), idempotencyKey)
          : await salesApi.reverse(sale.id, reasonInput.trim(), idempotencyKey);
      showToast({
        title:
          kind === 'cancel'
            ? `Draft sale ${updated.sale_reference} cancelled`
            : `Posted sale ${updated.sale_reference} reversed and stock restored`,
        variant: 'info',
      });
      setActionMode('none');
      onUpdated(updated);
    } catch (err) {
      setActionError(
        isApiError(err) ? err.message : `Failed to ${kind} sale.`,
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Drawer
      open={Boolean(sale)}
      onClose={() => {
        if (!submitting) onClose();
      }}
      eyebrow={sale.sale_reference}
      title={sale.customer_name || 'Walk-in Customer'}
      subtitle={`Sale Date: ${formatCalendarDate(sale.sale_date)}${sale.customer_phone ? ` • ${sale.customer_phone}` : ''}`}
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
            {sale.status === 'POSTED' && (
              <>
                <RoleGuard allOf={[PERMISSIONS.BATCHES_READ]}>
                  <Link
                    to="/inventory"
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-turquoise hover:bg-teal-tint font-label text-label-md"
                  >
                    <MaterialIcon name="inventory_2" size={16} />
                    <span>View Inventory</span>
                  </Link>
                </RoleGuard>
                <RoleGuard allOf={[PERMISSIONS.SALES_REVERSE]}>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => {
                      setActionError(null);
                      setReasonInput('');
                      setIdempotencyKey(createIdempotencyKey());
                      setActionMode('reverse');
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-error text-error hover:bg-error-container font-label text-label-md"
                  >
                    <span>Reverse Sale</span>
                  </button>
                </RoleGuard>
              </>
            )}

            {sale.status === 'DRAFT' && (
              <RoleGuard allOf={[PERMISSIONS.SALES_CREATE]}>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => onEditDraft(sale)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md"
                >
                  <MaterialIcon name="edit" size={16} />
                  <span>Edit Draft</span>
                </button>
                <button
                  type="button"
                  disabled={submitting || previewLoading || sale.lines.length === 0}
                  onClick={handleRunPreview}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-turquoise text-turquoise hover:bg-teal-tint font-label text-label-md disabled:opacity-50"
                >
                  <span>{previewLoading ? 'Checking FEFO...' : 'Preview FEFO'}</span>
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => {
                    setActionError(null);
                    setReasonInput('');
                    setIdempotencyKey(createIdempotencyKey());
                    setActionMode('cancel');
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-error text-error hover:bg-error-container font-label text-label-md"
                >
                  <span>Cancel Draft</span>
                </button>
                <button
                  type="button"
                  disabled={submitting || sale.lines.length === 0}
                  onClick={() => {
                    setActionError(null);
                    setIdempotencyKey(createIdempotencyKey());
                    setActionMode('post');
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md disabled:opacity-50"
                >
                  <MaterialIcon name="task_alt" size={16} />
                  <span>Post Sale</span>
                </button>
              </RoleGuard>
            )}
          </div>
        </div>
      }
    >
      {/* Inline Confirmation / Error Alerts */}
      {actionMode === 'post' && (
        <div className="p-4 rounded-md bg-warning-container text-on-warning-container border border-light-outline-variant space-y-3">
          <div className="flex items-start gap-2.5">
            <MaterialIcon name="point_of_sale" size={20} className="shrink-0 mt-0.5" />
            <div>
              <p className="font-title text-title-md">Confirm Atomic FEFO Posting</p>
              <p className="font-body text-body-sm mt-0.5">
                Posting {sale.sale_reference} atomically allocates earliest-expiry eligible
                batches, deducts sellable stock, and records ledger entries.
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
              onClick={handlePostSale}
              className="px-4 py-1.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md disabled:opacity-50"
            >
              {submitting ? 'Posting...' : 'Confirm Post Sale'}
            </button>
          </div>
        </div>
      )}

      {(actionMode === 'cancel' || actionMode === 'reverse') && (
        <div className="p-4 rounded-md bg-error-container text-on-error-container border border-light-outline-variant space-y-3">
          <p className="font-title text-title-md">
            {actionMode === 'cancel' ? 'Cancel Draft Sale' : 'Reverse Posted Sale'}
          </p>
          <FormField
            id="sale-action-reason"
            label={actionMode === 'cancel' ? 'Cancellation Reason' : 'Reversal Reason'}
            required
            error={actionError ?? undefined}
          >
            <input
              id="sale-action-reason"
              type="text"
              placeholder={
                actionMode === 'cancel'
                  ? 'e.g., Customer abandoned draft order'
                  : 'e.g., Incorrect dispensing quantity entered'
              }
              value={reasonInput}
              onChange={(e) => {
                setReasonInput(e.target.value);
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
              onClick={() =>
                handleReasonAction(actionMode === 'cancel' ? 'cancel' : 'reverse')
              }
              className="px-4 py-1.5 rounded-md bg-error text-on-error font-label text-label-md disabled:opacity-50"
            >
              {submitting
                ? 'Processing...'
                : actionMode === 'cancel'
                  ? 'Confirm Cancel'
                  : 'Confirm Reverse'}
            </button>
          </div>
        </div>
      )}

      {previewError && (
        <div
          role="alert"
          className="p-3.5 rounded-md bg-error-container text-on-error-container font-body text-body-sm flex items-start gap-2.5"
        >
          <MaterialIcon name="error" size={18} className="shrink-0 mt-0.5" />
          <div>
            <p className="font-label text-label-md">FEFO Allocation Check Failed</p>
            <p className="mt-0.5">{previewError}</p>
          </div>
        </div>
      )}

      {/* Dry-run FEFO Preview Card */}
      {preview && sale.status === 'DRAFT' && (
        <section className="p-4 rounded-md bg-teal-tint/60 border border-turquoise/40 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-title text-title-md text-light-on-surface">
                Backend FEFO Allocation Preview
              </h3>
              <p className="font-body text-body-sm text-light-on-surface-variant">
                Business Date: {formatCalendarDate(preview.business_date)} • No inventory deducted yet
              </p>
            </div>
            <StatusBadge tone="teal">Dry-Run Validated</StatusBadge>
          </div>

          <div className="space-y-2">
            {preview.lines.map((pline) => {
              const med = medicineMap[pline.medicine_id];
              return (
                <div
                  key={pline.sale_line_id}
                  className="p-3 rounded-md bg-light-surface-container-lowest border border-light-outline-variant space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-label text-label-md text-light-on-surface">
                      {med?.name ?? 'Medicine'}
                    </span>
                    <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                      Requested: {formatQuantity(pline.requested_quantity)}
                    </span>
                  </div>
                  {pline.allocations.map((alloc, idx) => (
                    <div
                      key={`${alloc.batch_id}-${idx}`}
                      className="flex flex-wrap items-center justify-between gap-2 text-body-sm tabular-nums pl-2 border-l-2 border-turquoise"
                    >
                      <span className="font-mono text-mono-md text-light-on-surface">
                        {alloc.batch_number} (Exp {formatCalendarDate(alloc.expiry_date)})
                      </span>
                      <span className="text-light-on-surface-variant">
                        Qty: <strong>{formatQuantity(alloc.allocated_quantity)}</strong>
                        {canReadCosts && alloc.line_cogs !== undefined
                          ? ` • Est. COGS ${formatInr(alloc.line_cogs)}`
                          : ''}
                      </span>
                    </div>
                  ))}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Header Metadata */}
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Sale Summary
          </h3>
          <StatusBadge tone={statusMeta.tone} withDot>
            {statusMeta.label}
          </StatusBadge>
        </div>
        <dl className="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Customer</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {sale.customer_name || 'Walk-in Customer'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Phone / Ref</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {[sale.customer_phone, sale.customer_reference].filter(Boolean).join(' • ') || '—'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Sale Date</dt>
            <dd className="font-body text-body-md text-light-on-surface tabular-nums mt-0.5">
              {formatCalendarDate(sale.sale_date)}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              {sale.posted_at ? 'Posted At' : 'Created At'}
            </dt>
            <dd className="font-body text-body-sm text-light-on-surface-variant tabular-nums mt-0.5">
              {formatDateTime(sale.posted_at ?? sale.created_at)}
            </dd>
          </div>
          {sale.notes && (
            <div className="col-span-2">
              <dt className="font-label text-label-sm text-light-on-surface-variant">Notes</dt>
              <dd className="font-body text-body-sm text-light-on-surface mt-0.5">{sale.notes}</dd>
            </div>
          )}
          {sale.reversal_reason && (
            <div className="col-span-2">
              <dt className="font-label text-label-sm text-error">Reversal Reason</dt>
              <dd className="font-body text-body-sm text-on-error-container mt-0.5">
                {sale.reversal_reason}
              </dd>
            </div>
          )}
          {sale.cancel_reason && (
            <div className="col-span-2">
              <dt className="font-label text-label-sm text-error">Cancellation Reason</dt>
              <dd className="font-body text-body-sm text-on-error-container mt-0.5">
                {sale.cancel_reason}
              </dd>
            </div>
          )}
        </dl>
      </section>

      {/* Billing Totals & Protected COGS */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Billing &amp; Financial Totals
        </h3>
        <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-1.5">
          {invoice && (
            <div className="flex justify-between text-body-sm pb-1 border-b border-light-outline-variant">
              <span className="text-light-on-surface-variant">Pharmacy</span>
              <span className="font-label text-label-sm text-light-on-surface">
                {invoice.pharmacy_name}
              </span>
            </div>
          )}
          <div className="flex justify-between text-body-sm">
            <span className="text-light-on-surface-variant">Gross Sales</span>
            <span className="tabular-nums text-light-on-surface">{formatInr(sale.gross_sales)}</span>
          </div>
          <div className="flex justify-between text-body-sm">
            <span className="text-light-on-surface-variant">Discounts</span>
            <span className="tabular-nums text-light-on-surface">
              -{formatInr(sale.discount_amount)}
            </span>
          </div>
          <div className="flex justify-between text-body-sm">
            <span className="text-light-on-surface-variant">Revenue (Excl. Tax)</span>
            <span className="tabular-nums text-light-on-surface">
              {formatInr(sale.revenue_excl_tax)}
            </span>
          </div>
          <div className="flex justify-between text-body-sm">
            <span className="text-light-on-surface-variant">Tax (GST)</span>
            <span className="tabular-nums text-light-on-surface">{formatInr(sale.tax_amount)}</span>
          </div>
          <div className="flex justify-between pt-2 border-t border-light-outline-variant font-title text-title-md">
            <span>Grand Total</span>
            <span className="tabular-nums text-light-primary">{formatInr(sale.grand_total)}</span>
          </div>

          {hasCogsProfit ? (
            <div className="pt-2 mt-2 border-t border-light-outline-variant space-y-1">
              <div className="flex justify-between text-body-sm">
                <span className="text-light-on-surface-variant">Total COGS (FIFO Lots)</span>
                <span className="tabular-nums text-light-on-surface">
                  {formatInr(sale.total_cogs)}
                </span>
              </div>
              <div className="flex justify-between text-body-sm font-semibold">
                <span className="text-light-on-surface-variant">Gross Profit</span>
                <span className="tabular-nums text-success">{formatInr(sale.gross_profit)}</span>
              </div>
            </div>
          ) : (
            <p className="pt-2 mt-2 border-t border-light-outline-variant font-body text-body-sm text-light-on-surface-variant">
              COGS and gross profit figures are restricted for your role.
            </p>
          )}
        </div>
      </section>

      {/* Line Items & Allocated Batches */}
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Sale Lines &amp; Batch Allocations ({sale.lines.length})
          </h3>
          {invoiceLoading && (
            <span className="font-body text-body-sm text-light-on-surface-variant">
              Loading invoice labels...
            </span>
          )}
        </div>

        <div className="space-y-2.5">
          {sale.lines.map((line) => {
            const med = medicineMap[line.medicine_id];
            const invLine = invoice?.lines.find((il) => il.sale_line_id === line.id);
            return (
              <div
                key={line.id}
                className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-2"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-title text-title-md text-light-on-surface">
                      {invLine?.medicine_name ?? med?.name ?? 'Medicine'}
                    </p>
                    <p className="font-mono text-mono-md text-light-on-surface-variant">
                      {invLine?.medicine_code ?? med?.medicine_code ?? line.medicine_id.slice(0, 8)}
                    </p>
                  </div>
                  <span className="font-label text-label-md text-light-on-surface tabular-nums">
                    {formatInr(line.line_total)}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-body-sm text-light-on-surface-variant tabular-nums">
                  <span>Qty: {formatQuantity(line.requested_quantity)}</span>
                  <span>Unit Price: {formatInr(line.unit_price)}</span>
                  <span>
                    GST: {line.gst_rate}% ({line.tax_mode})
                  </span>
                  {Number(line.discount_amount) > 0 && (
                    <span>Disc: -{formatInr(line.discount_amount)}</span>
                  )}
                </div>

                {line.allocations.length > 0 && (
                  <div className="pt-2 border-t border-light-outline-variant space-y-1">
                    <span className="font-label text-label-sm text-turquoise block">
                      FEFO Batch Allocations
                    </span>
                    {line.allocations.map((alloc) => {
                      const batch = batchMap[alloc.batch_id];
                      return (
                        <div
                          key={alloc.id}
                          className="flex flex-wrap items-center justify-between gap-2 text-body-sm tabular-nums"
                        >
                          <span className="font-mono text-mono-md text-light-on-surface">
                            {batch?.batch_number ??
                              invLine?.batches.join(', ') ??
                              alloc.batch_id.slice(0, 8)}
                            {batch?.expiry_date
                              ? ` (Exp ${formatCalendarDate(batch.expiry_date)})`
                              : ''}
                          </span>
                          <span className="text-light-on-surface-variant">
                            Qty: <strong>{formatQuantity(alloc.allocated_quantity)}</strong>
                            {canReadCosts && alloc.line_cogs !== undefined
                              ? ` • COGS ${formatInr(alloc.line_cogs)}`
                              : ''}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </Drawer>
  );
}
