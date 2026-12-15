import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { createIdempotencyKey } from '../../api/client';
import { returnsApi } from '../../api/endpoints/returns';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type {
  MedicineRead,
  PurchaseRead,
  SupplierRead,
  SupplierReturnCreate,
  SupplierReturnLineCreate,
  SupplierReturnRead,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import {
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  Modal,
  useToast,
} from '../../components/ui';
import { formatInr, formatQuantity } from '../../utils/currency';
import { formatCalendarDate } from '../../utils/date';
import { buildSuggestedReturnReference, getTodayReturnDate } from './returnHelpers';

interface DraftSupplierReturnLine {
  purchase_line_id: string;
  returned_quantity: string;
}

export interface SupplierReturnFormModalProps {
  open: boolean;
  receivedPurchases: PurchaseRead[];
  defaultPurchaseId?: string;
  medicineMap: Record<string, MedicineRead>;
  supplierMap: Record<string, SupplierRead>;
  onClose: () => void;
  onCreated: (created: SupplierReturnRead) => void;
}

export function SupplierReturnFormModal({
  open,
  receivedPurchases,
  defaultPurchaseId,
  medicineMap,
  supplierMap,
  onClose,
  onCreated,
}: SupplierReturnFormModalProps) {
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);

  const [purchaseId, setPurchaseId] = useState('');
  const [returnReference, setReturnReference] = useState('');
  const [returnDate, setReturnDate] = useState('');
  const [returnReason, setReturnReason] = useState('');
  const [lines, setLines] = useState<DraftSupplierReturnLine[]>([]);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState('');

  const selectedPurchase = useMemo(
    () => receivedPurchases.find((p) => p.id === purchaseId) ?? null,
    [receivedPurchases, purchaseId],
  );

  useEffect(() => {
    if (!open) return;
    const initPurId =
      defaultPurchaseId && receivedPurchases.some((p) => p.id === defaultPurchaseId)
        ? defaultPurchaseId
        : (receivedPurchases[0]?.id ?? '');
    setPurchaseId(initPurId);
    setReturnReference(buildSuggestedReturnReference('RET-S'));
    setReturnDate(getTodayReturnDate());
    setReturnReason('');
    setFieldErrors({});
    setServerError(null);
    setSubmitting(false);
    setIdempotencyKey(createIdempotencyKey());
  }, [open, defaultPurchaseId, receivedPurchases]);

  useEffect(() => {
    if (!open) return;
    const firstLineId = selectedPurchase?.lines[0]?.id ?? '';
    setLines([{ purchase_line_id: firstLineId, returned_quantity: '' }]);
  }, [open, purchaseId, selectedPurchase?.lines.length]);

  function validate(): Record<string, string> {
    const errors: Record<string, string> = {};
    if (!purchaseId) errors.purchase_id = 'Select a received purchase.';
    if (!returnReference.trim()) errors.return_reference = 'Return reference is required.';
    if (returnReason.trim().length < 3) {
      errors.return_reason = 'Reason must be at least 3 characters.';
    }
    if (lines.length === 0) errors.lines = 'Add at least one purchase line.';
    lines.forEach((line, idx) => {
      if (!line.purchase_line_id) {
        errors[`line_${idx}_pl`] = 'Select a received purchase line.';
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
      const payloadLines: SupplierReturnLineCreate[] = lines.map((l) => ({
        purchase_line_id: l.purchase_line_id,
        returned_quantity: l.returned_quantity.trim(),
      }));
      const payload: SupplierReturnCreate = {
        return_reference: returnReference.trim(),
        return_date: returnDate.trim() || null,
        return_reason: returnReason.trim(),
        lines: payloadLines,
      };
      const created = await returnsApi.createForPurchase(
        purchaseId,
        payload,
        idempotencyKey,
      );
      showToast({
        title: `Supplier return ${created.return_reference} posted`,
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
        setServerError('Unable to create supplier return.');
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
      title="New Supplier Return"
      subtitle="Return unconsumed stock from a RECEIVED purchase line back to its supplier."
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
            form="supplier-return-form"
            disabled={submitting || receivedPurchases.length === 0}
            className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg disabled:opacity-50"
          >
            {submitting ? 'Posting...' : 'Post Supplier Return'}
          </button>
        </>
      }
    >
      {serverError && (
        <div
          role="alert"
          className="mb-4 p-3 rounded-md bg-error-container text-on-error-container font-body text-body-sm flex items-start gap-2"
        >
          <MaterialIcon name="error" size={18} className="shrink-0 mt-0.5" />
          <span>{serverError}</span>
        </div>
      )}

      <form id="supplier-return-form" onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <FormField
            id="sup-ret-purchase"
            label="Received Purchase"
            required
            error={fieldErrors.purchase_id}
          >
            <select
              id="sup-ret-purchase"
              value={purchaseId}
              onChange={(e) => {
                setPurchaseId(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.purchase_id ? inputErrorClasses : inputBaseClasses}
            >
              {receivedPurchases.length === 0 ? (
                <option value="">No received purchases available</option>
              ) : (
                receivedPurchases.map((p) => {
                  const supName =
                    (typeof p.supplier_snapshot?.name === 'string' &&
                      p.supplier_snapshot.name) ||
                    supplierMap[p.supplier_id]?.name ||
                    'Supplier';
                  return (
                    <option key={p.id} value={p.id}>
                      {p.purchase_reference} — {supName} ({formatCalendarDate(p.purchase_date)})
                    </option>
                  );
                })
              )}
            </select>
          </FormField>

          <FormField
            id="sup-ret-ref"
            label="Return Reference"
            required
            error={fieldErrors.return_reference}
          >
            <input
              id="sup-ret-ref"
              type="text"
              value={returnReference}
              onChange={(e) => {
                setReturnReference(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={`${fieldErrors.return_reference ? inputErrorClasses : inputBaseClasses} font-mono`}
            />
          </FormField>

          <FormField id="sup-ret-date" label="Return Date">
            <input
              id="sup-ret-date"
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
            id="sup-ret-reason"
            label="Return Reason"
            required
            error={fieldErrors.return_reason}
          >
            <input
              id="sup-ret-reason"
              type="text"
              placeholder="e.g., Short-dated shipment recall by distributor"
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
              Purchase Receipt Lines ({lines.length})
            </h3>
            {(selectedPurchase?.lines.length ?? 0) > 1 && (
              <button
                type="button"
                onClick={() =>
                  setLines((prev) => [
                    ...prev,
                    {
                      purchase_line_id: selectedPurchase?.lines[0]?.id ?? '',
                      returned_quantity: '',
                    },
                  ])
                }
                className="inline-flex items-center gap-1 px-3 py-1 rounded-md border border-light-outline-variant text-turquoise hover:bg-teal-tint font-label text-label-sm"
              >
                <MaterialIcon name="add" size={16} />
                <span>Add Line</span>
              </button>
            )}
          </div>

          {lines.map((line, idx) => (
            <div
              key={`sup-line-${idx}`}
              className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant grid grid-cols-1 sm:grid-cols-3 gap-3"
            >
              <FormField
                id={`sup-ret-line-${idx}-pl`}
                label="Purchase Line"
                required
                error={fieldErrors[`line_${idx}_pl`]}
                className="sm:col-span-2"
              >
                <select
                  id={`sup-ret-line-${idx}-pl`}
                  value={line.purchase_line_id}
                  onChange={(e) => {
                    const val = e.target.value;
                    setLines((prev) =>
                      prev.map((r, i) => (i === idx ? { ...r, purchase_line_id: val } : r)),
                    );
                    setIdempotencyKey(createIdempotencyKey());
                  }}
                  className={inputBaseClasses}
                >
                  <option value="">Select receipt line...</option>
                  {(selectedPurchase?.lines ?? []).map((pl) => {
                    const med = medicineMap[pl.medicine_id];
                    const costSuffix =
                      canReadCosts && pl.unit_cost !== undefined
                        ? ` @ ${formatInr(pl.unit_cost)}`
                        : '';
                    return (
                      <option key={pl.id} value={pl.id}>
                        {med?.name ?? 'Medicine'} — Batch {pl.batch_number} (Rcvd:{' '}
                        {formatQuantity(pl.received_quantity)}
                        {costSuffix})
                      </option>
                    );
                  })}
                </select>
              </FormField>

              <FormField
                id={`sup-ret-line-${idx}-qty`}
                label="Returned Qty"
                required
                error={fieldErrors[`line_${idx}_qty`]}
              >
                <input
                  id={`sup-ret-line-${idx}-qty`}
                  type="number"
                  step="any"
                  min="0.001"
                  placeholder="e.g., 10"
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
            </div>
          ))}
        </div>
      </form>
    </Modal>
  );
}
