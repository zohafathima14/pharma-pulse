import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { createIdempotencyKey } from '../../api/client';
import { returnsApi } from '../../api/endpoints/returns';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type {
  BatchRead,
  MedicineRead,
  ReturnCondition,
  SaleRead,
  SaleReturnCreate,
  SaleReturnLineCreate,
  SaleReturnRead,
} from '../../api/types';
import {
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  Modal,
  useToast,
} from '../../components/ui';
import { formatQuantity } from '../../utils/currency';
import { formatCalendarDate } from '../../utils/date';
import {
  buildSuggestedReturnReference,
  getTodayReturnDate,
  RETURN_CONDITION_OPTIONS,
} from './returnHelpers';

interface DraftReturnLine {
  selectionKey: string; // `${saleLineId}::${batchId}`
  returned_quantity: string;
  return_condition: ReturnCondition;
}

export interface CustomerReturnFormModalProps {
  open: boolean;
  postedSales: SaleRead[];
  defaultSaleId?: string;
  medicineMap: Record<string, MedicineRead>;
  batchMap: Record<string, BatchRead>;
  onClose: () => void;
  onCreated: (created: SaleReturnRead) => void;
}

export function CustomerReturnFormModal({
  open,
  postedSales,
  defaultSaleId,
  medicineMap,
  batchMap,
  onClose,
  onCreated,
}: CustomerReturnFormModalProps) {
  const { showToast } = useToast();

  const [saleId, setSaleId] = useState('');
  const [returnReference, setReturnReference] = useState('');
  const [returnDate, setReturnDate] = useState('');
  const [returnReason, setReturnReason] = useState('');
  const [lines, setLines] = useState<DraftReturnLine[]>([]);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState('');

  const selectedSale = useMemo(
    () => postedSales.find((s) => s.id === saleId) ?? null,
    [postedSales, saleId],
  );

  // Build selectable (SaleLine, BatchAllocation) pairs from the posted sale.
  const lineBatchOptions = useMemo(() => {
    if (!selectedSale) return [];
    const options: Array<{
      key: string;
      saleLineId: string;
      batchId: string;
      label: string;
      allocatedQty: string;
    }> = [];

    for (const sl of selectedSale.lines) {
      const med = medicineMap[sl.medicine_id];
      const medLabel = med ? `${med.name} (${med.medicine_code})` : sl.medicine_id.slice(0, 8);
      for (const alloc of sl.allocations) {
        const batch = batchMap[alloc.batch_id];
        const batchLabel = batch?.batch_number ?? alloc.batch_id.slice(0, 8);
        options.push({
          key: `${sl.id}::${alloc.batch_id}`,
          saleLineId: sl.id,
          batchId: alloc.batch_id,
          allocatedQty: alloc.allocated_quantity,
          label: `${medLabel} — Batch ${batchLabel} (Sold: ${formatQuantity(alloc.allocated_quantity)})`,
        });
      }
    }
    return options;
  }, [selectedSale, medicineMap, batchMap]);

  useEffect(() => {
    if (!open) return;
    const initSaleId =
      defaultSaleId && postedSales.some((s) => s.id === defaultSaleId)
        ? defaultSaleId
        : (postedSales[0]?.id ?? '');
    setSaleId(initSaleId);
    setReturnReference(buildSuggestedReturnReference('RET-C'));
    setReturnDate(getTodayReturnDate());
    setReturnReason('');
    setFieldErrors({});
    setServerError(null);
    setSubmitting(false);
    setIdempotencyKey(createIdempotencyKey());
  }, [open, defaultSaleId, postedSales]);

  // Reset line selection cleanly when saleId or options change.
  useEffect(() => {
    if (!open) return;
    setLines([
      {
        selectionKey: lineBatchOptions[0]?.key ?? '',
        returned_quantity: '',
        return_condition: 'SEALED_GOOD',
      },
    ]);
  }, [open, saleId, lineBatchOptions.length]);

  function validate(): Record<string, string> {
    const errors: Record<string, string> = {};
    if (!saleId) errors.sale_id = 'Select a posted sale.';
    if (!returnReference.trim()) errors.return_reference = 'Return reference is required.';
    if (returnReason.trim().length < 3) {
      errors.return_reason = 'Reason must be at least 3 characters.';
    }
    if (lines.length === 0) {
      errors.lines = 'Add at least one returned item.';
    }
    lines.forEach((line, idx) => {
      if (!line.selectionKey) {
        errors[`line_${idx}_batch`] = 'Select a sold batch item.';
      }
      const qty = Number(line.returned_quantity);
      if (!line.returned_quantity.trim() || !Number.isFinite(qty) || qty <= 0) {
        errors[`line_${idx}_qty`] = 'Positive return quantity required.';
      }
    });
    return errors;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setServerError(null);
    const errors = validate();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors({});
    setSubmitting(true);

    try {
      const payloadLines: SaleReturnLineCreate[] = lines.map((line) => {
        const [saleLineId, batchId] = line.selectionKey.split('::');
        return {
          original_sale_line_id: saleLineId || null,
          batch_id: batchId ?? '',
          returned_quantity: line.returned_quantity.trim(),
          return_condition: line.return_condition,
        };
      });

      const payload: SaleReturnCreate = {
        return_reference: returnReference.trim(),
        original_sale_id: saleId,
        return_date: returnDate.trim() || null,
        return_reason: returnReason.trim(),
        lines: payloadLines,
      };

      const created = await returnsApi.createForSale(saleId, payload, idempotencyKey);
      showToast({
        title: `Return ${created.return_reference} recorded into quarantine`,
        variant: 'success',
      });
      onCreated(created);
      onClose();
    } catch (err) {
      if (isApiError(err)) {
        const mapped = extractFieldErrorMap(err);
        if (Object.keys(mapped).length > 0) setFieldErrors(mapped);
        setServerError(err.message);
      } else {
        setServerError('Unable to submit customer return.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!submitting) onClose();
      }}
      title="New Customer Return"
      subtitle="Returned items enter QUARANTINE immediately and require authorized inspection before resale."
      maxWidthClass="max-w-2xl"
      footer={
        <>
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-lg"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="customer-return-form"
            disabled={submitting || postedSales.length === 0}
            className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg disabled:opacity-50"
          >
            {submitting ? 'Submitting...' : 'Submit to Quarantine'}
          </button>
        </>
      }
    >
      <div className="mb-4 p-3 rounded-md bg-warning-container text-on-warning-container font-body text-body-sm flex items-start gap-2">
        <MaterialIcon name="science" size={18} className="shrink-0 mt-0.5" />
        <span>
          Returned goods always enter <strong>QUARANTINE</strong> regardless of condition.
          Only ADMIN or MANAGER can inspect and release eligible stock.
        </span>
      </div>

      {serverError && (
        <div
          role="alert"
          className="mb-4 p-3 rounded-md bg-error-container text-on-error-container font-body text-body-sm flex items-start gap-2"
        >
          <MaterialIcon name="error" size={18} className="shrink-0 mt-0.5" />
          <span>{serverError}</span>
        </div>
      )}

      <form id="customer-return-form" onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <FormField
            id="cust-ret-sale"
            label="Original Posted Sale"
            required
            error={fieldErrors.sale_id}
          >
            <select
              id="cust-ret-sale"
              value={saleId}
              onChange={(e) => {
                setSaleId(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.sale_id ? inputErrorClasses : inputBaseClasses}
            >
              {postedSales.length === 0 ? (
                <option value="">No posted sales available</option>
              ) : (
                postedSales.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.sale_reference} ({formatCalendarDate(s.sale_date)})
                    {s.customer_name ? ` — ${s.customer_name}` : ''}
                  </option>
                ))
              )}
            </select>
          </FormField>

          <FormField
            id="cust-ret-ref"
            label="Return Reference"
            required
            error={fieldErrors.return_reference}
          >
            <input
              id="cust-ret-ref"
              type="text"
              value={returnReference}
              onChange={(e) => {
                setReturnReference(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={`${fieldErrors.return_reference ? inputErrorClasses : inputBaseClasses} font-mono`}
            />
          </FormField>

          <FormField id="cust-ret-date" label="Return Date">
            <input
              id="cust-ret-date"
              type="date"
              value={returnDate}
              onChange={(e) => {
                setReturnDate(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={inputBaseClasses}
            />
          </FormField>

          <FormField
            id="cust-ret-reason"
            label="Return Reason"
            required
            error={fieldErrors.return_reason}
          >
            <input
              id="cust-ret-reason"
              type="text"
              placeholder="e.g., Patient returned unopened strips"
              value={returnReason}
              onChange={(e) => {
                setReturnReason(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.return_reason ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>
        </div>

        <div className="space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-title text-title-md text-light-on-surface">
              Returned Items ({lines.length})
            </h3>
            {lineBatchOptions.length > 1 && (
              <button
                type="button"
                onClick={() =>
                  setLines((prev) => [
                    ...prev,
                    {
                      selectionKey: lineBatchOptions[0]?.key ?? '',
                      returned_quantity: '',
                      return_condition: 'SEALED_GOOD',
                    },
                  ])
                }
                className="inline-flex items-center gap-1 px-3 py-1 rounded-md border border-light-outline-variant text-turquoise hover:bg-teal-tint font-label text-label-sm"
              >
                <MaterialIcon name="add" size={16} />
                <span>Add Batch Line</span>
              </button>
            )}
          </div>

          {lines.map((line, idx) => (
            <div
              key={`ret-line-${idx}`}
              className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-label text-label-sm text-light-on-surface">
                  Item #{idx + 1}
                </span>
                {lines.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-error hover:underline font-label text-label-sm"
                  >
                    Remove
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <FormField
                  id={`cust-ret-line-${idx}-batch`}
                  label="Sold Medicine & Batch"
                  required
                  error={fieldErrors[`line_${idx}_batch`]}
                  className="sm:col-span-3"
                >
                  <select
                    id={`cust-ret-line-${idx}-batch`}
                    value={line.selectionKey}
                    onChange={(e) => {
                      const val = e.target.value;
                      setLines((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, selectionKey: val } : r)),
                      );
                      setIdempotencyKey(createIdempotencyKey());
                    }}
                    className={inputBaseClasses}
                  >
                    <option value="">Select allocated batch...</option>
                    {lineBatchOptions.map((opt) => (
                      <option key={opt.key} value={opt.key}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField
                  id={`cust-ret-line-${idx}-qty`}
                  label="Returned Qty"
                  required
                  error={fieldErrors[`line_${idx}_qty`]}
                >
                  <input
                    id={`cust-ret-line-${idx}-qty`}
                    type="number"
                    step="any"
                    min="0.001"
                    placeholder="e.g., 5"
                    value={line.returned_quantity}
                    onChange={(e) => {
                      const val = e.target.value;
                      setLines((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, returned_quantity: val } : r)),
                      );
                      setIdempotencyKey(createIdempotencyKey());
                    }}
                    className={`${fieldErrors[`line_${idx}_qty`] ? inputErrorClasses : inputBaseClasses} tabular-nums`}
                  />
                </FormField>

                <FormField
                  id={`cust-ret-line-${idx}-cond`}
                  label="Condition"
                  required
                  className="sm:col-span-2"
                >
                  <select
                    id={`cust-ret-line-${idx}-cond`}
                    value={line.return_condition}
                    onChange={(e) => {
                      const val = e.target.value as ReturnCondition;
                      setLines((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, return_condition: val } : r)),
                      );
                      setIdempotencyKey(createIdempotencyKey());
                    }}
                    className={inputBaseClasses}
                  >
                    {RETURN_CONDITION_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>
            </div>
          ))}
        </div>
      </form>
    </Modal>
  );
}
