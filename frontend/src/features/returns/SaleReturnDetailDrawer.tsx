import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { createIdempotencyKey } from '../../api/client';
import { returnsApi } from '../../api/endpoints/returns';
import { isApiError } from '../../api/errors';
import type {
  BatchRead,
  MedicineRead,
  ReturnInspectionClassification,
  ReturnInspectionRecordRead,
  SaleRead,
  SaleReturnRead,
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
import {
  INSPECTION_CLASSIFICATION_META,
  RETURN_APPROVAL_META,
  RETURN_CONDITION_OPTIONS,
  RETURN_LINE_STATUS_META,
} from './returnHelpers';

export interface SaleReturnDetailDrawerProps {
  saleReturn: SaleReturnRead | null;
  saleMap: Record<string, SaleRead>;
  medicineMap: Record<string, MedicineRead>;
  batchMap: Record<string, BatchRead>;
  onClose: () => void;
  onInspected: (updated: SaleReturnRead) => void;
}

interface LineDecisionInput {
  classification: ReturnInspectionClassification;
  quantity: string;
}

export function SaleReturnDetailDrawer({
  saleReturn,
  saleMap,
  medicineMap,
  batchMap,
  onClose,
  onInspected,
}: SaleReturnDetailDrawerProps) {
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);

  const [inspections, setInspections] = useState<ReturnInspectionRecordRead[]>([]);
  const [inspectOpen, setInspectOpen] = useState(false);
  const [inspectReason, setInspectReason] = useState('');
  const [decisions, setDecisions] = useState<Record<string, LineDecisionInput>>({});
  const [inspectError, setInspectError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState('');

  useEffect(() => {
    setInspectOpen(false);
    setInspectReason('');
    setInspectError(null);
    setSubmitting(false);
    setIdempotencyKey(createIdempotencyKey());
    if (!saleReturn) {
      setInspections([]);
      setDecisions({});
      return;
    }

    const initialDecisions: Record<string, LineDecisionInput> = {};
    for (const line of saleReturn.lines) {
      if (Number(line.quarantined_quantity) > 0) {
        initialDecisions[line.id] = {
          classification: 'APPROVED_FOR_RESALE',
          quantity: line.quarantined_quantity,
        };
      }
    }
    setDecisions(initialDecisions);

    const controller = new AbortController();
    returnsApi
      .getInspection(saleReturn.id, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setInspections(res.inspections);
        }
      })
      .catch(() => {
        // Non-fatal
      });
    return () => controller.abort();
  }, [saleReturn?.id, saleReturn?.updated_at]);

  const quarantinedLines = useMemo(
    () => (saleReturn?.lines ?? []).filter((l) => Number(l.quarantined_quantity) > 0),
    [saleReturn],
  );

  if (!saleReturn) {
    return null;
  }

  const approvalMeta = RETURN_APPROVAL_META[saleReturn.approval_status];
  const origSale = saleReturn.original_sale_id
    ? saleMap[saleReturn.original_sale_id]
    : undefined;
  const hasCogsReversed = canReadCosts && saleReturn.total_cogs_reversed !== undefined;

  async function handleInspectSubmit(e: FormEvent) {
    e.preventDefault();
    if (!saleReturn) return;
    if (inspectReason.trim().length < 3) {
      setInspectError('Inspection reason must be at least 3 characters.');
      return;
    }

    const linePayloads = quarantinedLines.map((line) => {
      const dec = decisions[line.id] ?? {
        classification: 'APPROVED_FOR_RESALE' as const,
        quantity: line.quarantined_quantity,
      };
      return {
        sale_return_line_id: line.id,
        classification: dec.classification,
        quantity: dec.quantity.trim() || line.quarantined_quantity,
      };
    });

    setSubmitting(true);
    setInspectError(null);
    try {
      const res = await returnsApi.inspect(
        saleReturn.id,
        { reason: inspectReason.trim(), lines: linePayloads },
        idempotencyKey,
      );
      setInspections(res.inspections);
      setInspectOpen(false);
      showToast({
        title: `Inspection recorded for ${res.sale_return.return_reference}`,
        variant: 'success',
      });
      onInspected(res.sale_return);
    } catch (err) {
      setInspectError(isApiError(err) ? err.message : 'Unable to record inspection.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Drawer
      open={Boolean(saleReturn)}
      onClose={() => {
        if (!submitting) onClose();
      }}
      eyebrow={saleReturn.return_reference}
      title={origSale ? `Sale ${origSale.sale_reference}` : 'Customer Sale Return'}
      subtitle={`Return Date: ${formatCalendarDate(saleReturn.return_date)}`}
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

          {quarantinedLines.length > 0 && !inspectOpen && (
            <RoleGuard allOf={[PERMISSIONS.RETURNS_APPROVE]}>
              <button
                type="button"
                onClick={() => {
                  setInspectError(null);
                  setIdempotencyKey(createIdempotencyKey());
                  setInspectOpen(true);
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md"
              >
                <MaterialIcon name="science" size={16} />
                <span>Inspect Quarantined Stock</span>
              </button>
            </RoleGuard>
          )}
        </div>
      }
    >
      {/* Authorized Quarantine Inspection Form */}
      {inspectOpen && quarantinedLines.length > 0 && (
        <form
          onSubmit={handleInspectSubmit}
          className="p-4 rounded-md bg-teal-tint/60 border border-turquoise/40 space-y-3"
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="font-title text-title-md text-light-on-surface">
                Quarantine Inspection Decision
              </h3>
              <p className="font-body text-body-sm text-light-on-surface-variant">
                Expired or blocked batches cannot be released to Sellable.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setInspectOpen(false)}
              className="text-light-on-surface-variant hover:text-light-on-surface font-label text-label-sm"
            >
              Cancel
            </button>
          </div>

          {inspectError && (
            <div
              role="alert"
              className="p-2.5 rounded bg-error-container text-on-error-container font-body text-body-sm"
            >
              {inspectError}
            </div>
          )}

          {quarantinedLines.map((line) => {
            const batch = batchMap[line.batch_id];
            const med = batch ? medicineMap[batch.medicine_id] : undefined;
            const dec = decisions[line.id] ?? {
              classification: 'APPROVED_FOR_RESALE' as const,
              quantity: line.quarantined_quantity,
            };
            return (
              <div
                key={`dec-${line.id}`}
                className="p-3 rounded bg-light-surface-container-lowest border border-light-outline-variant space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-body-sm">
                  <span className="font-title text-title-md text-light-on-surface">
                    {med?.name ?? 'Returned Item'} ({batch?.batch_number ?? line.batch_id.slice(0, 8)})
                  </span>
                  <span className="font-label text-label-sm text-warning tabular-nums">
                    Quarantined: {formatQuantity(line.quarantined_quantity)}
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <FormField
                    id={`insp-class-${line.id}`}
                    label="Classification"
                    className="sm:col-span-2"
                  >
                    <select
                      id={`insp-class-${line.id}`}
                      value={dec.classification}
                      onChange={(e) => {
                        const nextClass = e.target.value as ReturnInspectionClassification;
                        setDecisions((prev) => ({
                          ...prev,
                          [line.id]: { ...dec, classification: nextClass },
                        }));
                        setIdempotencyKey(createIdempotencyKey());
                      }}
                      className={inputBaseClasses}
                    >
                      {(Object.keys(INSPECTION_CLASSIFICATION_META) as ReturnInspectionClassification[]).map(
                        (cls) => (
                          <option key={cls} value={cls}>
                            {INSPECTION_CLASSIFICATION_META[cls].label}
                          </option>
                        ),
                      )}
                    </select>
                  </FormField>

                  <FormField id={`insp-qty-${line.id}`} label="Qty">
                    <input
                      id={`insp-qty-${line.id}`}
                      type="number"
                      step="any"
                      min="0.001"
                      value={dec.quantity}
                      onChange={(e) => {
                        const nextQty = e.target.value;
                        setDecisions((prev) => ({
                          ...prev,
                          [line.id]: { ...dec, quantity: nextQty },
                        }));
                        setIdempotencyKey(createIdempotencyKey());
                      }}
                      className={`${inputBaseClasses} tabular-nums`}
                    />
                  </FormField>
                </div>
              </div>
            );
          })}

          <FormField id="insp-reason" label="Inspection Reason" required>
            <input
              id="insp-reason"
              type="text"
              placeholder="e.g., Intact tamper seal and valid expiry verified by pharmacist"
              value={inspectReason}
              onChange={(e) => {
                setInspectReason(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={inspectError ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md disabled:opacity-50"
            >
              {submitting ? 'Applying...' : 'Confirm Inspection Decision'}
            </button>
          </div>
        </form>
      )}

      {/* Return Summary */}
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Customer Return Summary
          </h3>
          <StatusBadge tone={approvalMeta.tone} withDot>
            {approvalMeta.label}
          </StatusBadge>
        </div>

        <dl className="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Original Sale
            </dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
              {origSale?.sale_reference ?? saleReturn.original_sale_id ?? '—'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Return Date
            </dt>
            <dd className="font-body text-body-md text-light-on-surface tabular-nums mt-0.5">
              {formatCalendarDate(saleReturn.return_date)}
            </dd>
          </div>
          <div className="col-span-2">
            <dt className="font-label text-label-sm text-light-on-surface-variant">Reason</dt>
            <dd className="font-body text-body-md text-light-on-surface mt-0.5">
              {saleReturn.return_reason}
            </dd>
          </div>
        </dl>
      </section>

      {/* Financial Refund Summary */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Refund &amp; Reversal Summary
        </h3>
        <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-1.5">
          <div className="flex justify-between text-body-sm">
            <span className="text-light-on-surface-variant">Refund Subtotal</span>
            <span className="tabular-nums text-light-on-surface">
              {formatInr(saleReturn.refund_subtotal)}
            </span>
          </div>
          <div className="flex justify-between text-body-sm">
            <span className="text-light-on-surface-variant">Refund Tax</span>
            <span className="tabular-nums text-light-on-surface">
              {formatInr(saleReturn.refund_tax)}
            </span>
          </div>
          <div className="flex justify-between pt-2 border-t border-light-outline-variant font-title text-title-md">
            <span>Refund Total</span>
            <span className="tabular-nums text-light-primary">
              {formatInr(saleReturn.refund_total)}
            </span>
          </div>
          {hasCogsReversed ? (
            <div className="flex justify-between pt-2 border-t border-light-outline-variant text-body-sm">
              <span className="text-light-on-surface-variant">Total COGS Reversed</span>
              <span className="tabular-nums text-light-on-surface">
                {formatInr(saleReturn.total_cogs_reversed)}
              </span>
            </div>
          ) : (
            <p className="pt-2 border-t border-light-outline-variant font-body text-body-sm text-light-on-surface-variant">
              COGS reversal amounts are restricted for your role.
            </p>
          )}
        </div>
      </section>

      {/* Returned Lines & Quarantine Status */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Returned Lines &amp; Quarantine Status ({saleReturn.lines.length})
        </h3>
        <div className="space-y-2.5">
          {saleReturn.lines.map((line) => {
            const batch = batchMap[line.batch_id];
            const med = batch ? medicineMap[batch.medicine_id] : undefined;
            const lineStatus = RETURN_LINE_STATUS_META[line.inspection_status];
            const condLabel =
              RETURN_CONDITION_OPTIONS.find((o) => o.value === line.return_condition)
                ?.label ?? line.return_condition;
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
                      Batch: {batch?.batch_number ?? line.batch_id.slice(0, 8)} • Condition:{' '}
                      {condLabel}
                    </p>
                  </div>
                  <StatusBadge tone={lineStatus.tone} withDot>
                    {lineStatus.label}
                  </StatusBadge>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-body-sm tabular-nums">
                  <div className="p-2 rounded bg-light-surface-container-lowest border border-light-outline-variant">
                    <span className="text-light-on-surface-variant block text-label-sm">
                      Returned
                    </span>
                    <strong>{formatQuantity(line.returned_quantity)}</strong>
                  </div>
                  <div className="p-2 rounded bg-warning-container text-on-warning-container">
                    <span className="block text-label-sm">Quarantined</span>
                    <strong>{formatQuantity(line.quarantined_quantity)}</strong>
                  </div>
                  <div className="p-2 rounded bg-success-container text-on-success-container">
                    <span className="block text-label-sm">Approved Resale</span>
                    <strong>{formatQuantity(line.approved_quantity)}</strong>
                  </div>
                  <div className="p-2 rounded bg-error-container text-on-error-container">
                    <span className="block text-label-sm">Damaged / Disp.</span>
                    <strong>
                      {formatQuantity(
                        Number(line.damaged_quantity) + Number(line.disposed_quantity),
                      )}
                    </strong>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {inspections.length > 0 && (
        <section className="space-y-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Inspection History ({inspections.length})
          </h3>
          <div className="space-y-2">
            {inspections.map((rec) => {
              const clsMeta = INSPECTION_CLASSIFICATION_META[rec.classification];
              return (
                <div
                  key={rec.id}
                  className="p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant flex flex-wrap items-center justify-between gap-2"
                >
                  <div>
                    <StatusBadge tone={clsMeta.tone}>{clsMeta.label}</StatusBadge>
                    <p className="font-body text-body-sm text-light-on-surface mt-1">
                      {rec.reason}
                    </p>
                  </div>
                  <div className="text-right text-body-sm tabular-nums text-light-on-surface-variant">
                    <p className="font-label text-label-sm text-light-on-surface">
                      Qty: {formatQuantity(rec.quantity)}
                    </p>
                    <p>{formatDateTime(rec.inspected_at)}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}
    </Drawer>
  );
}
