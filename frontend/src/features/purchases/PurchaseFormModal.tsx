import { useEffect, useState, type FormEvent } from 'react';
import { createIdempotencyKey } from '../../api/client';
import { purchasesApi } from '../../api/endpoints/purchases';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type {
  DiscountType,
  MedicineRead,
  PurchaseCreate,
  PurchaseLineCreate,
  PurchaseRead,
  SupplierRead,
  TaxCalculationMode,
} from '../../api/types';
import {
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  Modal,
  useToast,
} from '../../components/ui';
import {
  buildSuggestedPurchaseReference,
  getTodayIsoDate,
  isValidExactDate,
} from './purchaseHelpers';

interface DraftLineState {
  existingLineId?: string;
  medicine_id: string;
  batch_number: string;
  manufacturing_date: string;
  expiry_date: string;
  ordered_quantity: string;
  received_quantity: string;
  unit_cost: string;
  gst_rate: string;
  tax_mode: TaxCalculationMode;
  discount_type: DiscountType;
  discount_value: string;
}

export interface PurchaseFormModalProps {
  open: boolean;
  editingPurchase: PurchaseRead | null;
  medicines: MedicineRead[];
  suppliers: SupplierRead[];
  onClose: () => void;
  onSaved: (purchase: PurchaseRead) => void;
}

function emptyLine(defaultMedId: string): DraftLineState {
  return {
    medicine_id: defaultMedId,
    batch_number: '',
    manufacturing_date: '',
    expiry_date: '',
    ordered_quantity: '',
    received_quantity: '',
    unit_cost: '',
    gst_rate: '0',
    tax_mode: 'EXCLUSIVE',
    discount_type: 'NONE',
    discount_value: '0',
  };
}

export function PurchaseFormModal({
  open,
  editingPurchase,
  medicines,
  suppliers,
  onClose,
  onSaved,
}: PurchaseFormModalProps) {
  const { showToast } = useToast();
  const isEdit = Boolean(editingPurchase);

  const activeMedicines = medicines.filter((m) => m.is_active);
  const activeSuppliers = suppliers.filter((s) => s.is_active);

  const [purchaseReference, setPurchaseReference] = useState('');
  const [supplierId, setSupplierId] = useState('');
  const [purchaseDate, setPurchaseDate] = useState('');
  const [invoiceReference, setInvoiceReference] = useState('');
  const [invoiceDate, setInvoiceDate] = useState('');
  const [discountType, setDiscountType] = useState<DiscountType>('NONE');
  const [discountValue, setDiscountValue] = useState('0');
  const [notes, setNotes] = useState('');
  const [lines, setLines] = useState<DraftLineState[]>([]);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState('');

  useEffect(() => {
    if (!open) return;
    setFieldErrors({});
    setServerError(null);
    setSubmitting(false);
    setIdempotencyKey(createIdempotencyKey());

    if (editingPurchase) {
      setPurchaseReference(editingPurchase.purchase_reference);
      setSupplierId(editingPurchase.supplier_id);
      setPurchaseDate(editingPurchase.purchase_date);
      setInvoiceReference(editingPurchase.invoice_reference);
      setInvoiceDate(editingPurchase.invoice_date ?? '');
      setDiscountType(editingPurchase.discount_type ?? 'NONE');
      setDiscountValue(editingPurchase.discount_value ?? '0');
      setNotes(editingPurchase.notes ?? '');
      setLines(
        editingPurchase.lines.map((l) => ({
          existingLineId: l.id,
          medicine_id: l.medicine_id,
          batch_number: l.batch_number,
          manufacturing_date: l.manufacturing_date ?? '',
          expiry_date: l.expiry_date,
          ordered_quantity: l.ordered_quantity,
          received_quantity: l.received_quantity,
          unit_cost: l.unit_cost ?? '0',
          gst_rate: l.gst_rate ?? '0',
          tax_mode: 'EXCLUSIVE',
          discount_type: l.discount_type ?? 'NONE',
          discount_value: l.discount_value ?? '0',
        })),
      );
    } else {
      setPurchaseReference(buildSuggestedPurchaseReference());
      setSupplierId(activeSuppliers[0]?.id ?? suppliers[0]?.id ?? '');
      setPurchaseDate(getTodayIsoDate());
      setInvoiceReference('');
      setInvoiceDate('');
      setDiscountType('NONE');
      setDiscountValue('0');
      setNotes('');
      setLines([emptyLine(activeMedicines[0]?.id ?? medicines[0]?.id ?? '')]);
    }
  }, [open, editingPurchase, medicines, suppliers]);

  function updateLine(index: number, patch: Partial<DraftLineState>) {
    setLines((prev) =>
      prev.map((row, idx) => {
        if (idx !== index) return row;
        const next = { ...row, ...patch };
        if (patch.discount_type === 'NONE') {
          next.discount_value = '0';
        }
        return next;
      }),
    );
    setIdempotencyKey(createIdempotencyKey());
  }

  function validate(): Record<string, string> {
    const errors: Record<string, string> = {};
    if (!purchaseReference.trim()) {
      errors.purchase_reference = 'Purchase reference is required.';
    }
    if (!supplierId) {
      errors.supplier_id = 'Select a supplier.';
    }
    if (!isValidExactDate(purchaseDate)) {
      errors.purchase_date = 'Enter an exact purchase date (YYYY-MM-DD).';
    }
    if (!invoiceReference.trim()) {
      errors.invoice_reference = 'Supplier invoice reference is required.';
    }
    if (invoiceDate.trim() && !isValidExactDate(invoiceDate)) {
      errors.invoice_date = 'Invoice date must be YYYY-MM-DD.';
    }
    const hdrDisc = Number(discountValue);
    if (!Number.isFinite(hdrDisc) || hdrDisc < 0) {
      errors.discount_value = 'Discount must be 0 or greater.';
    } else if (discountType === 'NONE' && hdrDisc !== 0) {
      errors.discount_value = 'Discount value must be 0 when type is None.';
    } else if (discountType === 'PERCENTAGE' && hdrDisc > 100) {
      errors.discount_value = 'Percentage discount cannot exceed 100.';
    }

    if (lines.length === 0) {
      errors.lines = 'Add at least one medicine batch line.';
    }

    lines.forEach((line, idx) => {
      if (!line.medicine_id) {
        errors[`line_${idx}_medicine_id`] = 'Medicine required.';
      }
      if (!line.batch_number.trim()) {
        errors[`line_${idx}_batch_number`] = 'Batch # required.';
      }
      if (!isValidExactDate(line.expiry_date)) {
        errors[`line_${idx}_expiry_date`] = 'Exact expiry date (YYYY-MM-DD) required.';
      }
      if (line.manufacturing_date.trim() && !isValidExactDate(line.manufacturing_date)) {
        errors[`line_${idx}_manufacturing_date`] = 'Must be YYYY-MM-DD.';
      }
      if (
        isValidExactDate(line.manufacturing_date) &&
        isValidExactDate(line.expiry_date) &&
        line.manufacturing_date > line.expiry_date
      ) {
        errors[`line_${idx}_manufacturing_date`] = 'Cannot be after expiry date.';
      }
      const qtyNum = Number(line.received_quantity || line.ordered_quantity);
      if (!Number.isFinite(qtyNum) || qtyNum <= 0) {
        errors[`line_${idx}_qty`] = 'Positive quantity required.';
      }
      const costNum = Number(line.unit_cost);
      if (!line.unit_cost.trim() || !Number.isFinite(costNum) || costNum < 0) {
        errors[`line_${idx}_unit_cost`] = 'Non-negative unit cost required.';
      }
    });

    return errors;
  }

  function toLinePayload(line: DraftLineState): PurchaseLineCreate {
    const qty = (line.received_quantity || line.ordered_quantity).trim();
    const ordQty = (line.ordered_quantity || qty).trim();
    return {
      medicine_id: line.medicine_id,
      batch_number: line.batch_number.trim(),
      manufacturing_date: line.manufacturing_date.trim() || null,
      expiry_date: line.expiry_date.trim(),
      ordered_quantity: ordQty,
      received_quantity: qty,
      unit_cost: line.unit_cost.trim(),
      gst_rate: line.gst_rate.trim() || '0',
      tax_mode: line.tax_mode,
      discount_type: line.discount_type,
      discount_value: line.discount_type === 'NONE' ? '0' : line.discount_value.trim() || '0',
    };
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
      if (editingPurchase) {
        let updated = await purchasesApi.updateDraft(editingPurchase.id, {
          purchase_date: purchaseDate.trim(),
          invoice_reference: invoiceReference.trim(),
          invoice_date: invoiceDate.trim() || null,
          discount_type: discountType,
          discount_value: discountType === 'NONE' ? '0' : discountValue.trim() || '0',
          notes: notes.trim() || null,
        });

        for (const line of lines) {
          const linePayload = toLinePayload(line);
          if (line.existingLineId) {
            updated = await purchasesApi.updateLine(
              editingPurchase.id,
              line.existingLineId,
              {
                batch_number: linePayload.batch_number,
                manufacturing_date: linePayload.manufacturing_date,
                expiry_date: linePayload.expiry_date,
                ordered_quantity: linePayload.ordered_quantity ?? undefined,
                received_quantity: linePayload.received_quantity ?? undefined,
                unit_cost: linePayload.unit_cost,
                gst_rate: linePayload.gst_rate,
                tax_mode: linePayload.tax_mode,
                discount_type: linePayload.discount_type,
                discount_value: linePayload.discount_value,
              },
            );
          } else {
            updated = await purchasesApi.addLine(editingPurchase.id, linePayload);
          }
        }

        showToast({
          title: `Draft purchase ${updated.purchase_reference} updated`,
          variant: 'success',
        });
        onSaved(updated);
        onClose();
      } else {
        const payload: PurchaseCreate = {
          purchase_reference: purchaseReference.trim(),
          supplier_id: supplierId,
          purchase_date: purchaseDate.trim(),
          invoice_reference: invoiceReference.trim(),
          invoice_date: invoiceDate.trim() || null,
          discount_type: discountType,
          discount_value: discountType === 'NONE' ? '0' : discountValue.trim() || '0',
          notes: notes.trim() || null,
          lines: lines.map(toLinePayload),
        };
        const created = await purchasesApi.createDraft(payload, idempotencyKey);
        showToast({
          title: `Draft purchase ${created.purchase_reference} created`,
          description: 'Inventory will update only after receiving the draft.',
          variant: 'success',
        });
        onSaved(created);
        onClose();
      }
    } catch (err) {
      if (isApiError(err)) {
        const mapped = extractFieldErrorMap(err);
        if (Object.keys(mapped).length > 0) setFieldErrors(mapped);
        setServerError(err.message);
      } else {
        setServerError('Unable to save draft purchase.');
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
      title={isEdit ? `Edit Draft ${editingPurchase?.purchase_reference}` : 'New Purchase Draft'}
      subtitle="Draft purchases do not add batch stock until explicitly received."
      maxWidthClass="max-w-3xl"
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
            form="purchase-draft-form"
            disabled={submitting}
            className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg disabled:opacity-50"
          >
            {submitting ? 'Saving...' : isEdit ? 'Save Draft Changes' : 'Save Purchase Draft'}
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

      <form id="purchase-draft-form" onSubmit={handleSubmit} className="space-y-5">
        {/* Header Metadata */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <FormField
            id="pur-ref"
            label="Purchase Reference"
            required
            error={fieldErrors.purchase_reference}
          >
            <input
              id="pur-ref"
              type="text"
              disabled={isEdit}
              value={purchaseReference}
              onChange={(e) => {
                setPurchaseReference(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={`${fieldErrors.purchase_reference ? inputErrorClasses : inputBaseClasses} font-mono`}
            />
          </FormField>

          <FormField
            id="pur-supplier"
            label="Supplier"
            required
            error={fieldErrors.supplier_id}
          >
            <select
              id="pur-supplier"
              disabled={isEdit}
              value={supplierId}
              onChange={(e) => {
                setSupplierId(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.supplier_id ? inputErrorClasses : inputBaseClasses}
            >
              <option value="">Select supplier...</option>
              {(isEdit ? suppliers : activeSuppliers).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </FormField>

          <FormField
            id="pur-date"
            label="Purchase Date"
            required
            error={fieldErrors.purchase_date}
          >
            <input
              id="pur-date"
              type="date"
              value={purchaseDate}
              onChange={(e) => {
                setPurchaseDate(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.purchase_date ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField
            id="pur-invoice-ref"
            label="Supplier Invoice Ref"
            required
            error={fieldErrors.invoice_reference}
          >
            <input
              id="pur-invoice-ref"
              type="text"
              placeholder="e.g., INV-2026-0091"
              value={invoiceReference}
              onChange={(e) => {
                setInvoiceReference(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={`${fieldErrors.invoice_reference ? inputErrorClasses : inputBaseClasses} font-mono`}
            />
          </FormField>

          <FormField
            id="pur-discount-type"
            label="Order Discount Type"
            error={fieldErrors.discount_type}
          >
            <select
              id="pur-discount-type"
              value={discountType}
              onChange={(e) => {
                const next = e.target.value as DiscountType;
                setDiscountType(next);
                if (next === 'NONE') setDiscountValue('0');
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={inputBaseClasses}
            >
              <option value="NONE">None</option>
              <option value="FLAT">Flat (₹)</option>
              <option value="PERCENTAGE">Percentage (%)</option>
            </select>
          </FormField>

          <FormField
            id="pur-discount-value"
            label="Order Discount Value"
            error={fieldErrors.discount_value}
          >
            <input
              id="pur-discount-value"
              type="number"
              step="any"
              min="0"
              disabled={discountType === 'NONE'}
              value={discountValue}
              onChange={(e) => {
                setDiscountValue(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={`${fieldErrors.discount_value ? inputErrorClasses : inputBaseClasses} tabular-nums`}
            />
          </FormField>
        </div>

        <FormField id="pur-notes" label="Notes (Optional)">
          <input
            id="pur-notes"
            type="text"
            placeholder="Delivery challan or storage notes..."
            value={notes}
            onChange={(e) => {
              setNotes(e.target.value);
              setIdempotencyKey(createIdempotencyKey());
            }}
            className={inputBaseClasses}
          />
        </FormField>

        {/* Purchase Lines */}
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-title text-title-md text-light-on-surface">
              Batch Line Items ({lines.length})
            </h3>
            <button
              type="button"
              onClick={() =>
                setLines((prev) => [
                  ...prev,
                  emptyLine(activeMedicines[0]?.id ?? medicines[0]?.id ?? ''),
                ])
              }
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-turquoise hover:bg-teal-tint font-label text-label-md"
            >
              <MaterialIcon name="add" size={16} />
              <span>Add Line</span>
            </button>
          </div>
          {fieldErrors.lines && (
            <p role="alert" className="font-body text-body-sm text-error">
              {fieldErrors.lines}
            </p>
          )}

          {lines.map((line, idx) => (
            <div
              key={line.existingLineId ?? `new-${idx}`}
              className="p-4 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-label text-label-md text-light-on-surface">
                  Line #{idx + 1}
                </span>
                {!line.existingLineId && lines.length > 1 && (
                  <button
                    type="button"
                    onClick={() =>
                      setLines((prev) => prev.filter((_, i) => i !== idx))
                    }
                    className="text-error hover:underline font-label text-label-sm"
                  >
                    Remove
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <FormField
                  id={`line-${idx}-med`}
                  label="Medicine"
                  required
                  error={fieldErrors[`line_${idx}_medicine_id`]}
                >
                  <select
                    id={`line-${idx}-med`}
                    disabled={Boolean(line.existingLineId)}
                    value={line.medicine_id}
                    onChange={(e) => updateLine(idx, { medicine_id: e.target.value })}
                    className={inputBaseClasses}
                  >
                    <option value="">Select medicine...</option>
                    {(line.existingLineId ? medicines : activeMedicines).map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name} ({m.medicine_code})
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField
                  id={`line-${idx}-batch`}
                  label="Batch #"
                  required
                  error={fieldErrors[`line_${idx}_batch_number`]}
                >
                  <input
                    id={`line-${idx}-batch`}
                    type="text"
                    placeholder="e.g., LOT-AMX-101"
                    value={line.batch_number}
                    onChange={(e) => updateLine(idx, { batch_number: e.target.value })}
                    className={`${fieldErrors[`line_${idx}_batch_number`] ? inputErrorClasses : inputBaseClasses} font-mono`}
                  />
                </FormField>

                <FormField
                  id={`line-${idx}-expiry`}
                  label="Expiry Date"
                  required
                  error={fieldErrors[`line_${idx}_expiry_date`]}
                >
                  <input
                    id={`line-${idx}-expiry`}
                    type="date"
                    value={line.expiry_date}
                    onChange={(e) => updateLine(idx, { expiry_date: e.target.value })}
                    className={
                      fieldErrors[`line_${idx}_expiry_date`] ? inputErrorClasses : inputBaseClasses
                    }
                  />
                </FormField>

                <FormField
                  id={`line-${idx}-qty`}
                  label="Quantity"
                  required
                  error={fieldErrors[`line_${idx}_qty`]}
                >
                  <input
                    id={`line-${idx}-qty`}
                    type="number"
                    step="any"
                    min="0.001"
                    placeholder="e.g., 100"
                    value={line.received_quantity || line.ordered_quantity}
                    onChange={(e) =>
                      updateLine(idx, {
                        ordered_quantity: e.target.value,
                        received_quantity: e.target.value,
                      })
                    }
                    className={`${fieldErrors[`line_${idx}_qty`] ? inputErrorClasses : inputBaseClasses} tabular-nums`}
                  />
                </FormField>

                <FormField
                  id={`line-${idx}-cost`}
                  label="Unit Cost (₹)"
                  required
                  error={fieldErrors[`line_${idx}_unit_cost`]}
                >
                  <input
                    id={`line-${idx}-cost`}
                    type="number"
                    step="any"
                    min="0"
                    placeholder="e.g., 45.00"
                    value={line.unit_cost}
                    onChange={(e) => updateLine(idx, { unit_cost: e.target.value })}
                    className={`${fieldErrors[`line_${idx}_unit_cost`] ? inputErrorClasses : inputBaseClasses} tabular-nums`}
                  />
                </FormField>

                <FormField id={`line-${idx}-gst`} label="GST %">
                  <input
                    id={`line-${idx}-gst`}
                    type="number"
                    step="any"
                    min="0"
                    max="100"
                    value={line.gst_rate}
                    onChange={(e) => updateLine(idx, { gst_rate: e.target.value })}
                    className={`${inputBaseClasses} tabular-nums`}
                  />
                </FormField>
              </div>
            </div>
          ))}
        </div>
      </form>
    </Modal>
  );
}
