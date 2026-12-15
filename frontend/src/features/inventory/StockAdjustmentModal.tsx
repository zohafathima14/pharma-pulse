import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { createIdempotencyKey } from '../../api/client';
import { batchesApi } from '../../api/endpoints/batches';
import { inventoryApi } from '../../api/endpoints/inventory';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type {
  AdjustmentSourceClassification,
  AdjustmentType,
  BatchRead,
  InventoryBucket,
  MedicineRead,
  StockAdjustmentCreate,
  StockAdjustmentRead,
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
  ADJUSTMENT_TYPE_META,
  BUCKET_LABELS,
  buildSuggestedAdjustmentReference,
  SOURCE_CLASSIFICATION_OPTIONS,
} from './inventoryHelpers';

type AdjustmentMode = 'deduct' | 'transfer' | 'increase';

export interface StockAdjustmentModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (adjustment: StockAdjustmentRead) => void;
  medicines: MedicineRead[];
  cachedBatches: BatchRead[];
  initialBatch?: BatchRead | null;
}

const ALL_BUCKETS: InventoryBucket[] = ['SELLABLE', 'QUARANTINED', 'BLOCKED'];

export function StockAdjustmentModal({
  open,
  onClose,
  onCreated,
  medicines,
  cachedBatches,
  initialBatch,
}: StockAdjustmentModalProps) {
  const { showToast } = useToast();

  const [step, setStep] = useState<'edit' | 'confirm'>('edit');
  const [adjustmentReference, setAdjustmentReference] = useState('');
  const [medicineId, setMedicineId] = useState('');
  const [batchId, setBatchId] = useState('');
  const [mode, setMode] = useState<AdjustmentMode>('deduct');
  const [inventoryBucket, setInventoryBucket] = useState<InventoryBucket>('SELLABLE');
  const [targetBucket, setTargetBucket] = useState<InventoryBucket>('QUARANTINED');
  const [adjustmentType, setAdjustmentType] = useState<AdjustmentType>('DAMAGED');
  const [sourceClassification, setSourceClassification] = useState<
    AdjustmentSourceClassification | ''
  >('');
  const [quantity, setQuantity] = useState('');
  const [reason, setReason] = useState('');
  const [referenceNote, setReferenceNote] = useState('');

  const [medicineBatches, setMedicineBatches] = useState<BatchRead[]>([]);
  const [loadingBatches, setLoadingBatches] = useState(false);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [idempotencyKey, setIdempotencyKey] = useState('');

  // Initialize form whenever modal opens.
  useEffect(() => {
    if (!open) return;
    setStep('edit');
    setAdjustmentReference(buildSuggestedAdjustmentReference());
    const initMedId = initialBatch?.medicine_id ?? medicines[0]?.id ?? '';
    setMedicineId(initMedId);
    setBatchId(initialBatch?.id ?? '');
    setMode('deduct');
    setInventoryBucket('SELLABLE');
    setTargetBucket('QUARANTINED');
    setAdjustmentType('DAMAGED');
    setSourceClassification('');
    setQuantity('');
    setReason('');
    setReferenceNote('');
    setFieldErrors({});
    setServerError(null);
    setIsSubmitting(false);
    setIdempotencyKey(createIdempotencyKey());
  }, [open, initialBatch, medicines]);

  // Load batches for the selected medicine so all lots are available.
  useEffect(() => {
    if (!open || !medicineId) {
      setMedicineBatches([]);
      return;
    }

    const fromCache = cachedBatches.filter((b) => b.medicine_id === medicineId);
    setMedicineBatches(fromCache);

    const controller = new AbortController();
    setLoadingBatches(true);
    batchesApi
      .listForMedicine(medicineId, { page: 1, page_size: 100 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setMedicineBatches(res.items);
        setBatchId((prev) => {
          if (initialBatch && initialBatch.medicine_id === medicineId) {
            return initialBatch.id;
          }
          if (prev && res.items.some((b) => b.id === prev)) {
            return prev;
          }
          return res.items[0]?.id ?? '';
        });
      })
      .catch(() => {
        // Keep cached batches if lookup request fails.
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingBatches(false);
        }
      });

    return () => controller.abort();
  }, [open, medicineId, cachedBatches, initialBatch]);

  const selectedMedicine = useMemo(
    () => medicines.find((m) => m.id === medicineId) ?? null,
    [medicines, medicineId],
  );
  const selectedBatch = useMemo(
    () => medicineBatches.find((b) => b.id === batchId) ?? null,
    [medicineBatches, batchId],
  );

  const allowedAdjustmentTypes = useMemo(() => {
    const entries = Object.entries(ADJUSTMENT_TYPE_META) as Array<
      [AdjustmentType, (typeof ADJUSTMENT_TYPE_META)[AdjustmentType]]
    >;
    if (mode === 'increase') {
      return entries.filter(([, meta]) => meta.allowedPositive);
    }
    return entries;
  }, [mode]);

  const allowedSourceClassifications = useMemo(() => {
    if (mode === 'increase') {
      return SOURCE_CLASSIFICATION_OPTIONS.filter((opt) => opt.allowedPositive);
    }
    return SOURCE_CLASSIFICATION_OPTIONS;
  }, [mode]);

  const availableTargetBuckets = useMemo(
    () => ALL_BUCKETS.filter((b) => b !== inventoryBucket),
    [inventoryBucket],
  );

  function handleModeChange(nextMode: AdjustmentMode) {
    setMode(nextMode);
    setStep('edit');
    setIdempotencyKey(createIdempotencyKey());
    setFieldErrors({});
    setServerError(null);

    if (nextMode === 'increase') {
      if (!ADJUSTMENT_TYPE_META[adjustmentType].allowedPositive) {
        setAdjustmentType('PHYSICAL_COUNT_DISCREPANCY');
      }
      if (
        !sourceClassification ||
        !SOURCE_CLASSIFICATION_OPTIONS.find((o) => o.value === sourceClassification)
          ?.allowedPositive
      ) {
        setSourceClassification('PHYSICAL_COUNT_SURPLUS');
      }
    } else if (nextMode === 'transfer') {
      if (targetBucket === inventoryBucket) {
        const fallback = ALL_BUCKETS.find((b) => b !== inventoryBucket) ?? 'QUARANTINED';
        setTargetBucket(fallback);
      }
      setSourceClassification('');
    }
  }

  function handleSourceBucketChange(nextBucket: InventoryBucket) {
    setInventoryBucket(nextBucket);
    if (targetBucket === nextBucket) {
      const fallback = ALL_BUCKETS.find((b) => b !== nextBucket) ?? 'QUARANTINED';
      setTargetBucket(fallback);
    }
    setIdempotencyKey(createIdempotencyKey());
  }

  function validateForm(): Record<string, string> {
    const errors: Record<string, string> = {};
    if (!adjustmentReference.trim()) {
      errors.adjustment_reference = 'Adjustment reference is required.';
    } else if (adjustmentReference.trim().length > 64) {
      errors.adjustment_reference = 'Maximum 64 characters allowed.';
    }
    if (!medicineId) {
      errors.medicine_id = 'Select a medicine.';
    }
    if (!batchId) {
      errors.batch_id = 'Select a batch.';
    }

    const qtyNum = Number(quantity);
    if (!quantity.trim() || !Number.isFinite(qtyNum) || qtyNum <= 0) {
      errors.quantity_change = 'Enter a positive quantity greater than zero.';
    }

    if (mode === 'transfer' && targetBucket === inventoryBucket) {
      errors.target_bucket = 'Target bucket must differ from source bucket.';
    }
    if (mode === 'increase' && !sourceClassification) {
      errors.source_classification =
        'Source classification is required for positive stock adjustments.';
    }

    const trimmedReason = reason.trim();
    if (trimmedReason.length < 3) {
      errors.reason = 'Reason must be at least 3 characters.';
    } else if (trimmedReason.length > 1000) {
      errors.reason = 'Reason cannot exceed 1000 characters.';
    }

    if (referenceNote.trim().length > 128) {
      errors.reference_note = 'Reference note cannot exceed 128 characters.';
    }

    return errors;
  }

  function buildPayload(): StockAdjustmentCreate {
    const cleanQty = quantity.trim();
    const signedQty = mode === 'increase' ? cleanQty : `-${cleanQty}`;
    return {
      adjustment_reference: adjustmentReference.trim(),
      medicine_id: medicineId,
      batch_id: batchId,
      adjustment_type: adjustmentType,
      source_classification:
        mode === 'transfer' ? null : sourceClassification || null,
      inventory_bucket: inventoryBucket,
      target_bucket: mode === 'transfer' ? targetBucket : null,
      quantity_change: signedQty,
      reason: reason.trim(),
      reference_note: referenceNote.trim() || null,
    };
  }

  function handleReviewSubmit(e: FormEvent) {
    e.preventDefault();
    setServerError(null);
    const errors = validateForm();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors({});
    setStep('confirm');
  }

  async function handleConfirmSubmit() {
    setIsSubmitting(true);
    setServerError(null);
    const payload = buildPayload();

    try {
      const created = await inventoryApi.createAdjustment(payload, idempotencyKey);
      showToast({
        title: `Adjustment ${created.adjustment_reference} recorded`,
        variant: 'success',
      });
      onCreated(created);
      onClose();
    } catch (err) {
      setStep('edit');
      if (isApiError(err)) {
        const mapped = extractFieldErrorMap(err);
        if (Object.keys(mapped).length > 0) {
          setFieldErrors(mapped);
        }
        setServerError(err.message);
      } else {
        setServerError('Unable to submit stock adjustment. Please retry.');
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  const currentBucketStock = useMemo(() => {
    if (!selectedBatch) return null;
    if (inventoryBucket === 'SELLABLE') return selectedBatch.sellable_quantity;
    if (inventoryBucket === 'QUARANTINED') return selectedBatch.quarantined_quantity;
    return selectedBatch.blocked_quantity;
  }, [selectedBatch, inventoryBucket]);

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!isSubmitting) onClose();
      }}
      title={step === 'confirm' ? 'Confirm Stock Adjustment' : 'New Stock Adjustment'}
      subtitle={
        step === 'confirm'
          ? 'Review quantities and audit reason before writing to the stock ledger.'
          : 'Apply an audited bucket adjustment or transfer across Sellable, Quarantined, or Blocked stock.'
      }
      maxWidthClass="max-w-xl"
      footer={
        step === 'confirm' ? (
          <>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setStep('edit')}
              className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-lg disabled:opacity-50"
            >
              Back to Edit
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={handleConfirmSubmit}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg disabled:opacity-50"
            >
              {isSubmitting ? 'Applying...' : 'Confirm Adjustment'}
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-lg"
            >
              Cancel
            </button>
            <button
              type="submit"
              form="stock-adjustment-form"
              className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg"
            >
              Review Adjustment
            </button>
          </>
        )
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

      {step === 'confirm' ? (
        <div className="space-y-4">
          <div className="p-3.5 rounded-md bg-warning-container text-on-warning-container font-body text-body-sm flex items-start gap-2.5">
            <MaterialIcon name="warning" size={18} className="shrink-0 mt-0.5" />
            <span>
              This operation updates batch bucket quantities immediately and records an
              immutable entry in the Stock Ledger and Audit Log.
            </span>
          </div>

          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-4 rounded-md bg-light-surface-container-low border border-light-outline-variant">
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant">Reference</dt>
              <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
                {adjustmentReference.trim()}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant">Type</dt>
              <dd className="font-label text-label-md text-light-on-surface mt-0.5">
                {ADJUSTMENT_TYPE_META[adjustmentType].label}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant">Medicine</dt>
              <dd className="font-title text-title-md text-light-on-surface mt-0.5">
                {selectedMedicine?.name ?? medicineId}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant">Batch</dt>
              <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
                {selectedBatch?.batch_number ?? batchId}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="font-label text-label-sm text-light-on-surface-variant">
                Stock Change
              </dt>
              <dd className="font-title text-title-md text-light-on-surface mt-0.5">
                {mode === 'transfer'
                  ? `Move ${formatQuantity(quantity)} from ${BUCKET_LABELS[inventoryBucket]} to ${BUCKET_LABELS[targetBucket]}`
                  : `${mode === 'increase' ? '+' : '-'}${formatQuantity(quantity)} in ${BUCKET_LABELS[inventoryBucket]}`}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="font-label text-label-sm text-light-on-surface-variant">Reason</dt>
              <dd className="font-body text-body-md text-light-on-surface mt-0.5">
                {reason.trim()}
              </dd>
            </div>
            {referenceNote.trim() && (
              <div className="sm:col-span-2">
                <dt className="font-label text-label-sm text-light-on-surface-variant">
                  Reference Note
                </dt>
                <dd className="font-body text-body-sm text-light-on-surface-variant mt-0.5">
                  {referenceNote.trim()}
                </dd>
              </div>
            )}
          </dl>
        </div>
      ) : (
        <form id="stock-adjustment-form" onSubmit={handleReviewSubmit} className="space-y-4">
          <div className="grid grid-cols-3 gap-2" role="group" aria-label="Adjustment mode">
            {(
              [
                { value: 'deduct', label: 'Deduct Stock (-)' },
                { value: 'transfer', label: 'Move Bucket (→)' },
                { value: 'increase', label: 'Add Surplus (+)' },
              ] as const
            ).map((opt) => {
              const active = mode === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => handleModeChange(opt.value)}
                  className={`py-2 px-3 rounded-md border font-label text-label-sm transition-colors duration-state-change ${
                    active
                      ? 'bg-light-primary text-light-on-primary border-light-primary'
                      : 'bg-light-surface-container-low text-light-on-surface-variant border-light-outline-variant hover:bg-light-surface-container'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <FormField
              label="Adjustment Reference"
              id="adj-reference"
              required
              error={fieldErrors.adjustment_reference}
            >
              <input
                id="adj-reference"
                type="text"
                value={adjustmentReference}
                onChange={(e) => {
                  setAdjustmentReference(e.target.value);
                  setIdempotencyKey(createIdempotencyKey());
                }}
                className={`${fieldErrors.adjustment_reference ? inputErrorClasses : inputBaseClasses} font-mono`}
              />
            </FormField>

            <FormField
              label="Medicine"
              id="adj-medicine"
              required
              error={fieldErrors.medicine_id}
            >
              <select
                id="adj-medicine"
                value={medicineId}
                disabled={Boolean(initialBatch)}
                onChange={(e) => {
                  setMedicineId(e.target.value);
                  setBatchId('');
                  setIdempotencyKey(createIdempotencyKey());
                }}
                className={fieldErrors.medicine_id ? inputErrorClasses : inputBaseClasses}
              >
                <option value="">Select medicine...</option>
                {medicines.map((med) => (
                  <option key={med.id} value={med.id}>
                    {med.name} ({med.medicine_code})
                  </option>
                ))}
              </select>
            </FormField>

            <FormField label="Batch" id="adj-batch" required error={fieldErrors.batch_id}>
              <select
                id="adj-batch"
                value={batchId}
                disabled={Boolean(initialBatch) || loadingBatches}
                onChange={(e) => {
                  setBatchId(e.target.value);
                  setIdempotencyKey(createIdempotencyKey());
                }}
                className={`${fieldErrors.batch_id ? inputErrorClasses : inputBaseClasses} font-mono`}
              >
                <option value="">
                  {loadingBatches ? 'Loading batches...' : 'Select batch...'}
                </option>
                {medicineBatches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.batch_number} (Exp: {formatCalendarDate(b.expiry_date)})
                  </option>
                ))}
              </select>
            </FormField>

            <FormField
              label="Adjustment Type"
              id="adj-type"
              required
              error={fieldErrors.adjustment_type}
            >
              <select
                id="adj-type"
                value={adjustmentType}
                onChange={(e) => {
                  setAdjustmentType(e.target.value as AdjustmentType);
                  setIdempotencyKey(createIdempotencyKey());
                }}
                className={fieldErrors.adjustment_type ? inputErrorClasses : inputBaseClasses}
              >
                {allowedAdjustmentTypes.map(([value, meta]) => (
                  <option key={value} value={value}>
                    {meta.label}
                  </option>
                ))}
              </select>
            </FormField>

            <FormField
              label={mode === 'transfer' ? 'Source Bucket' : 'Inventory Bucket'}
              id="adj-source-bucket"
              required
              error={fieldErrors.inventory_bucket}
            >
              <select
                id="adj-source-bucket"
                value={inventoryBucket}
                onChange={(e) => handleSourceBucketChange(e.target.value as InventoryBucket)}
                className={fieldErrors.inventory_bucket ? inputErrorClasses : inputBaseClasses}
              >
                {ALL_BUCKETS.map((bucket) => (
                  <option key={bucket} value={bucket}>
                    {BUCKET_LABELS[bucket]}
                  </option>
                ))}
              </select>
            </FormField>

            {mode === 'transfer' ? (
              <FormField
                label="Target Bucket"
                id="adj-target-bucket"
                required
                error={fieldErrors.target_bucket}
              >
                <select
                  id="adj-target-bucket"
                  value={targetBucket}
                  onChange={(e) => {
                    setTargetBucket(e.target.value as InventoryBucket);
                    setIdempotencyKey(createIdempotencyKey());
                  }}
                  className={fieldErrors.target_bucket ? inputErrorClasses : inputBaseClasses}
                >
                  {availableTargetBuckets.map((bucket) => (
                    <option key={bucket} value={bucket}>
                      {BUCKET_LABELS[bucket]}
                    </option>
                  ))}
                </select>
              </FormField>
            ) : (
              <FormField
                label="Source Classification"
                id="adj-source-classification"
                required={mode === 'increase'}
                error={fieldErrors.source_classification}
              >
                <select
                  id="adj-source-classification"
                  value={sourceClassification}
                  onChange={(e) => {
                    setSourceClassification(
                      e.target.value as AdjustmentSourceClassification | '',
                    );
                    setIdempotencyKey(createIdempotencyKey());
                  }}
                  className={
                    fieldErrors.source_classification ? inputErrorClasses : inputBaseClasses
                  }
                >
                  {mode !== 'increase' && <option value="">Not specified</option>}
                  {allowedSourceClassifications.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </FormField>
            )}
          </div>

          {selectedBatch && (
            <div className="p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant flex flex-wrap items-center justify-between gap-2 text-body-sm">
              <span className="text-light-on-surface-variant">
                Current {BUCKET_LABELS[inventoryBucket]} stock:{' '}
                <strong className="text-light-on-surface tabular-nums">
                  {formatQuantity(currentBucketStock)}
                </strong>
                {selectedMedicine?.unit_of_measurement
                  ? ` ${selectedMedicine.unit_of_measurement}`
                  : ''}
              </span>
              <span className="text-light-on-surface-variant tabular-nums">
                Sellable: {formatQuantity(selectedBatch.sellable_quantity)} | Quarantined:{' '}
                {formatQuantity(selectedBatch.quarantined_quantity)} | Blocked:{' '}
                {formatQuantity(selectedBatch.blocked_quantity)}
              </span>
            </div>
          )}

          <FormField
            label="Quantity"
            id="adj-quantity"
            required
            error={fieldErrors.quantity_change}
          >
            <input
              id="adj-quantity"
              type="number"
              step="any"
              min="0.001"
              placeholder="e.g., 10"
              value={quantity}
              onChange={(e) => {
                setQuantity(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={`${fieldErrors.quantity_change ? inputErrorClasses : inputBaseClasses} tabular-nums`}
            />
          </FormField>

          <FormField label="Reason" id="adj-reason" required error={fieldErrors.reason}>
            <input
              id="adj-reason"
              type="text"
              placeholder="e.g., Damaged blister packs identified during shelf inspection"
              value={reason}
              onChange={(e) => {
                setReason(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.reason ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField
            label="Reference Note (Optional)"
            id="adj-reference-note"
            error={fieldErrors.reference_note}
          >
            <input
              id="adj-reference-note"
              type="text"
              placeholder="Optional incident number or supervisor sign-off..."
              value={referenceNote}
              onChange={(e) => {
                setReferenceNote(e.target.value);
                setIdempotencyKey(createIdempotencyKey());
              }}
              className={fieldErrors.reference_note ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>
        </form>
      )}
    </Modal>
  );
}
