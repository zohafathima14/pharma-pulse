import { useEffect, useState, type FormEvent } from 'react';
import { createIdempotencyKey } from '../../api/client';
import { salesApi } from '../../api/endpoints/sales';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type {
  DiscountType,
  MedicineRead,
  SaleCreate,
  SaleLineCreate,
  SalePreviewResponse,
  SaleRead,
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
  buildSuggestedSaleReference,
  getTodaySaleDate,
  isValidSaleDate,
} from './saleHelpers';

interface DraftSaleLineState {
  existingLineId?: string;
  medicine_id: string;
  requested_quantity: string;
  unit_price: string;
  gst_rate: string;
  tax_mode: TaxCalculationMode;
  discount_type: DiscountType;
  discount_value: string;
}

export interface SaleFormModalProps {
  open: boolean;
  editingSale: SaleRead | null;
  medicines: MedicineRead[];
  onClose: () => void;
  onSaved: (
    sale: SaleRead,
    preview?: SalePreviewResponse | null,
    previewError?: string | null,
  ) => void;
}

function emptySaleLine(defaultMedId: string): DraftSaleLineState {
  return {
    medicine_id: defaultMedId,
    requested_quantity: '',
    unit_price: '',
    gst_rate: '5',
    tax_mode: 'EXCLUSIVE',
    discount_type: 'NONE',
    discount_value: '0',
  };
}

export function SaleFormModal({
  open,
  editingSale,
  medicines,
  onClose,
  onSaved,
}: SaleFormModalProps) {
  const { showToast } = useToast();
  const isEdit = Boolean(editingSale);
  const activeMedicines = medicines.filter((m) => m.is_active);

  const [saleReference, setSaleReference] = useState('');
  const [saleDate, setSaleDate] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [customerPhone, setCustomerPhone] = useState('');
  const [customerReference, setCustomerReference] = useState('');
  const [discountType, setDiscountType] = useState<DiscountType>('NONE');
  const [discountValue, setDiscountValue] = useState('0');
  const [notes, setNotes] = useState('');
  const [items, setItems] = useState<DraftSaleLineState[]>([]);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submittingAction, setSubmittingAction] = useState<'none' | 'save' | 'preview'>('none');
  const [idempotencyKey, setIdempotencyKey] = useState('');

  useEffect(() => {
    if (!open) return;
    setFieldErrors({});
    setServerError(null);
    setSubmittingAction('none');
    setIdempotencyKey(createIdempotencyKey());

    if (editingSale) {
      setSaleReference(editingSale.sale_reference);
      setSaleDate(editingSale.sale_date);
      setCustomerName(editingSale.customer_name ?? '');
      setCustomerPhone(editingSale.customer_phone ?? '');
      setCustomerReference(editingSale.customer_reference ?? '');
      setDiscountType(editingSale.discount_type ?? 'NONE');
      setDiscountValue(editingSale.discount_value ?? '0');
      setNotes(editingSale.notes ?? '');
      setItems(
        editingSale.lines.map((l) => ({
          existingLineId: l.id,
          medicine_id: l.medicine_id,
          requested_quantity: l.requested_quantity,
          unit_price: l.unit_price,
          gst_rate: l.gst_rate,
          tax_mode: l.tax_mode,
          discount_type: l.discount_type,
          discount_value: l.discount_value,
        })),
      );
    } else {
      setSaleReference(buildSuggestedSaleReference());
      setSaleDate(getTodaySaleDate());
      setCustomerName('');
      setCustomerPhone('');
      setCustomerReference('');
      setDiscountType('NONE');
      setDiscountValue('0');
      setNotes('');
      setItems([emptySaleLine(activeMedicines[0]?.id ?? medicines[0]?.id ?? '')]);
    }
  }, [open, editingSale, medicines]);

  function updateItem(index: number, patch: Partial<DraftSaleLineState>) {
    setItems((prev) =>
      prev.map((row, idx) => {
        if (idx !== index) return row;
        const next = { ...row, ...patch };
        if (patch.discount_type === 'NONE') next.discount_value = '0';
        return next;
      }),
    );
    setIdempotencyKey(createIdempotencyKey());
  }

  function validate(): Record<string, string> {
    const errors: Record<string, string> = {};
    if (!saleReference.trim()) {
      errors.sale_reference = 'Sale reference is required.';
    }
    if (saleDate.trim() && !isValidSaleDate(saleDate)) {
      errors.sale_date = 'Enter an exact date (YYYY-MM-DD).';
    }
    const hdrDisc = Number(discountValue);
    if (!Number.isFinite(hdrDisc) || hdrDisc < 0) {
      errors.discount_value = 'Discount must be 0 or greater.';
    } else if (discountType === 'NONE' && hdrDisc !== 0) {
      errors.discount_value = 'Discount value must be 0 when type is None.';
    } else if (discountType === 'PERCENTAGE' && hdrDisc > 100) {
      errors.discount_value = 'Percentage discount cannot exceed 100.';
    }

    if (items.length === 0) {
      errors.items = 'Add at least one medicine line item.';
    }

    items.forEach((line, idx) => {
      if (!line.medicine_id) {
        errors[`item_${idx}_medicine_id`] = 'Medicine required.';
      }
      const qtyNum = Number(line.requested_quantity);
      if (!line.requested_quantity.trim() || !Number.isFinite(qtyNum) || qtyNum <= 0) {
        errors[`item_${idx}_qty`] = 'Positive quantity required.';
      }
      const priceNum = Number(line.unit_price);
      if (!line.unit_price.trim() || !Number.isFinite(priceNum) || priceNum < 0) {
        errors[`item_${idx}_price`] = 'Non-negative unit price required.';
      }
      const gstNum = Number(line.gst_rate);
      if (!Number.isFinite(gstNum) || gstNum < 0 || gstNum > 100) {
        errors[`item_${idx}_gst`] = 'GST % must be 0–100.';
      }
    });

    return errors;
  }

  function toLinePayload(line: DraftSaleLineState): SaleLineCreate {
    return {
      medicine_id: line.medicine_id,
      requested_quantity: line.requested_quantity.trim(),
      unit_price: line.unit_price.trim(),
      gst_rate: line.gst_rate.trim() || '0',
      tax_mode: line.tax_mode,
      discount_type: line.discount_type,
      discount_value: line.discount_type === 'NONE' ? '0' : line.discount_value.trim() || '0',
    };
  }

  async function submitWithMode(runPreview: boolean) {
    setServerError(null);
    const errors = validate();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors({});
    setSubmittingAction(runPreview ? 'preview' : 'save');

    try {
      let saved: SaleRead;
      if (editingSale) {
        saved = await salesApi.updateDraft(editingSale.id, {
          sale_date: saleDate.trim() || undefined,
          customer_name: customerName.trim() || null,
          customer_phone: customerPhone.trim() || null,
          customer_reference: customerReference.trim() || null,
          discount_type: discountType,
          discount_value: discountType === 'NONE' ? '0' : discountValue.trim() || '0',
          notes: notes.trim() || null,
        });

        for (const item of items) {
          const linePayload = toLinePayload(item);
          if (item.existingLineId) {
            saved = await salesApi.updateLine(editingSale.id, item.existingLineId, {
              requested_quantity: linePayload.requested_quantity,
              unit_price: linePayload.unit_price,
              gst_rate: linePayload.gst_rate,
              tax_mode: linePayload.tax_mode,
              discount_type: linePayload.discount_type,
              discount_value: linePayload.discount_value,
            });
          } else {
            saved = await salesApi.addLine(editingSale.id, linePayload);
          }
        }
      } else {
        const payload: SaleCreate = {
          sale_reference: saleReference.trim(),
          sale_date: saleDate.trim() || null,
          customer_name: customerName.trim() || null,
          customer_phone: customerPhone.trim() || null,
          customer_reference: customerReference.trim() || null,
          discount_type: discountType,
          discount_value: discountType === 'NONE' ? '0' : discountValue.trim() || '0',
          notes: notes.trim() || null,
          items: items.map(toLinePayload),
        };
        saved = await salesApi.createDraft(payload, idempotencyKey);
      }

      if (runPreview) {
        try {
          const previewRes = await salesApi.preview(saved.id);
          showToast({
            title: `Draft ${saved.sale_reference} saved & FEFO preview ready`,
            variant: 'success',
          });
          onSaved(saved, previewRes, null);
          onClose();
        } catch (previewErr) {
          const msg = isApiError(previewErr)
            ? previewErr.message
            : 'Insufficient stock or preview error.';
          showToast({
            title: `Draft ${saved.sale_reference} saved with allocation warning`,
            description: msg,
            variant: 'warning',
          });
          onSaved(saved, null, msg);
          onClose();
        }
      } else {
        showToast({
          title: `Draft sale ${saved.sale_reference} saved`,
          variant: 'success',
        });
        onSaved(saved, null, null);
        onClose();
      }
    } catch (err) {
      if (isApiError(err)) {
        const mapped = extractFieldErrorMap(err);
        if (Object.keys(mapped).length > 0) setFieldErrors(mapped);
        setServerError(err.message);
      } else {
        setServerError('Unable to save sale draft.');
      }
    } finally {
      setSubmittingAction('none');
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitWithMode(true);
  }

  const busy = submittingAction !== 'none';

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!busy) onClose();
      }}
      title={isEdit ? `Edit Draft ${editingSale?.sale_reference}` : 'New Sale Draft'}
      subtitle="Stock allocations follow backend FEFO rules automatically upon preview and posting."
      maxWidthClass="max-w-3xl"
      footer={
        <>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-lg"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void submitWithMode(false)}
            className="px-4 py-2 rounded-md border border-light-primary text-light-primary hover:bg-teal-tint font-label text-label-lg disabled:opacity-50"
          >
            {submittingAction === 'save' ? 'Saving...' : 'Save as Draft'}
          </button>
          <button
            type="submit"
            form="sale-draft-form"
            disabled={busy}
            className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg disabled:opacity-50"
          >
            {submittingAction === 'preview' ? 'Previewing FEFO...' : 'Save & Preview FEFO'}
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

      <form id="sale-draft-form" onSubmit={handleFormSubmit} className="space-y-5">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <FormField
            id="sale-ref"
            label="Sale Reference"
            required
            error={fieldErrors.sale_reference}
          >
            <input
              id="sale-ref"
              type="text"
              disabled={isEdit}
              value={saleReference}
              onChange={(e) => {
                setSaleReference(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={`${fieldErrors.sale_reference ? inputErrorClasses : inputBaseClasses} font-mono`}
            />
          </FormField>

          <FormField id="sale-date" label="Sale Date" error={fieldErrors.sale_date}>
            <input
              id="sale-date"
              type="date"
              value={saleDate}
              onChange={(e) => {
                setSaleDate(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.sale_date ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField id="sale-cust-name" label="Customer Name (Optional)">
            <input
              id="sale-cust-name"
              type="text"
              placeholder="Walk-in customer"
              value={customerName}
              onChange={(e) => {
                setCustomerName(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={inputBaseClasses}
            />
          </FormField>

          <FormField id="sale-cust-phone" label="Customer Phone (Optional)">
            <input
              id="sale-cust-phone"
              type="text"
              placeholder="e.g., 9876543210"
              value={customerPhone}
              onChange={(e) => {
                setCustomerPhone(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={inputBaseClasses}
            />
          </FormField>

          <FormField id="sale-discount-type" label="Sale Discount Type">
            <select
              id="sale-discount-type"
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
            id="sale-discount-value"
            label="Sale Discount Value"
            error={fieldErrors.discount_value}
          >
            <input
              id="sale-discount-value"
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

        <FormField id="sale-notes" label="Notes (Optional)">
          <input
            id="sale-notes"
            type="text"
            placeholder="Prescription or billing notes..."
            value={notes}
            onChange={(e) => {
              setNotes(e.target.value);
              setIdempotencyKey(createIdempotencyKey());
            }}
            className={inputBaseClasses}
          />
        </FormField>

        {/* Sale Line Items */}
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-title text-title-md text-light-on-surface">
              Dispensing Items ({items.length})
            </h3>
            <button
              type="button"
              onClick={() =>
                setItems((prev) => [
                  ...prev,
                  emptySaleLine(activeMedicines[0]?.id ?? medicines[0]?.id ?? ''),
                ])
              }
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-turquoise hover:bg-teal-tint font-label text-label-md"
            >
              <MaterialIcon name="add" size={16} />
              <span>Add Item</span>
            </button>
          </div>
          {fieldErrors.items && (
            <p role="alert" className="font-body text-body-sm text-error">
              {fieldErrors.items}
            </p>
          )}

          {items.map((line, idx) => (
            <div
              key={line.existingLineId ?? `sale-line-${idx}`}
              className="p-4 rounded-md bg-light-surface-container-low border border-light-outline-variant space-y-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-label text-label-md text-light-on-surface">
                  Item #{idx + 1}
                </span>
                {!line.existingLineId && items.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-error hover:underline font-label text-label-sm"
                  >
                    Remove
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <FormField
                  id={`sale-line-${idx}-med`}
                  label="Medicine"
                  required
                  error={fieldErrors[`item_${idx}_medicine_id`]}
                >
                  <select
                    id={`sale-line-${idx}-med`}
                    disabled={Boolean(line.existingLineId)}
                    value={line.medicine_id}
                    onChange={(e) => updateItem(idx, { medicine_id: e.target.value })}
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
                  id={`sale-line-${idx}-qty`}
                  label="Quantity"
                  required
                  error={fieldErrors[`item_${idx}_qty`]}
                >
                  <input
                    id={`sale-line-${idx}-qty`}
                    type="number"
                    step="any"
                    min="0.001"
                    placeholder="e.g., 10"
                    value={line.requested_quantity}
                    onChange={(e) =>
                      updateItem(idx, { requested_quantity: e.target.value })
                    }
                    className={`${fieldErrors[`item_${idx}_qty`] ? inputErrorClasses : inputBaseClasses} tabular-nums`}
                  />
                </FormField>

                <FormField
                  id={`sale-line-${idx}-price`}
                  label="Unit Price (₹)"
                  required
                  error={fieldErrors[`item_${idx}_price`]}
                >
                  <input
                    id={`sale-line-${idx}-price`}
                    type="number"
                    step="any"
                    min="0"
                    placeholder="e.g., 65.00"
                    value={line.unit_price}
                    onChange={(e) => updateItem(idx, { unit_price: e.target.value })}
                    className={`${fieldErrors[`item_${idx}_price`] ? inputErrorClasses : inputBaseClasses} tabular-nums`}
                  />
                </FormField>

                <FormField
                  id={`sale-line-${idx}-gst`}
                  label="GST %"
                  error={fieldErrors[`item_${idx}_gst`]}
                >
                  <input
                    id={`sale-line-${idx}-gst`}
                    type="number"
                    step="any"
                    min="0"
                    max="100"
                    value={line.gst_rate}
                    onChange={(e) => updateItem(idx, { gst_rate: e.target.value })}
                    className={`${inputBaseClasses} tabular-nums`}
                  />
                </FormField>

                <FormField id={`sale-line-${idx}-tax-mode`} label="Tax Mode">
                  <select
                    id={`sale-line-${idx}-tax-mode`}
                    value={line.tax_mode}
                    onChange={(e) =>
                      updateItem(idx, {
                        tax_mode: e.target.value as TaxCalculationMode,
                      })
                    }
                    className={inputBaseClasses}
                  >
                    <option value="EXCLUSIVE">Exclusive (+GST)</option>
                    <option value="INCLUSIVE">Inclusive (Incl. GST)</option>
                  </select>
                </FormField>

                <FormField id={`sale-line-${idx}-disc-type`} label="Line Discount">
                  <div className="flex gap-2">
                    <select
                      aria-label={`Item ${idx + 1} discount type`}
                      value={line.discount_type}
                      onChange={(e) =>
                        updateItem(idx, {
                          discount_type: e.target.value as DiscountType,
                        })
                      }
                      className={inputBaseClasses}
                    >
                      <option value="NONE">None</option>
                      <option value="FLAT">Flat</option>
                      <option value="PERCENTAGE">%</option>
                    </select>
                    <input
                      aria-label={`Item ${idx + 1} discount value`}
                      type="number"
                      step="any"
                      min="0"
                      disabled={line.discount_type === 'NONE'}
                      value={line.discount_value}
                      onChange={(e) => updateItem(idx, { discount_value: e.target.value })}
                      className={`${inputBaseClasses} w-24 tabular-nums`}
                    />
                  </div>
                </FormField>
              </div>
            </div>
          ))}
        </div>
      </form>
    </Modal>
  );
}
