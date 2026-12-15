import { useEffect, useState, type FormEvent } from 'react';
import { medicinesApi } from '../../api/endpoints/medicines';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type { MedicineCreate, MedicineRead, MedicineUpdate } from '../../api/types';
import {
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  Modal,
  useToast,
} from '../../components/ui';

export interface MedicineFormModalProps {
  open: boolean;
  medicine: MedicineRead | null;
  onClose: () => void;
  onSaved: (saved: MedicineRead, mode: 'create' | 'edit') => void;
}

interface MedicineFormState {
  medicine_code: string;
  name: string;
  generic_name: string;
  brand: string;
  manufacturer: string;
  category: string;
  dosage_form: string;
  strength: string;
  unit_of_measurement: string;
  barcode: string;
  reorder_level: string;
  target_stock: string;
  is_active: boolean;
}

const DECIMAL_3_RE = /^\d{1,9}(\.\d{1,3})?$/;

function toInitialState(medicine: MedicineRead | null): MedicineFormState {
  if (!medicine) {
    return {
      medicine_code: '',
      name: '',
      generic_name: '',
      brand: '',
      manufacturer: '',
      category: '',
      dosage_form: '',
      strength: '',
      unit_of_measurement: 'Tablets',
      barcode: '',
      reorder_level: '0.000',
      target_stock: '',
      is_active: true,
    };
  }
  return {
    medicine_code: medicine.medicine_code,
    name: medicine.name,
    generic_name: medicine.generic_name ?? '',
    brand: medicine.brand ?? '',
    manufacturer: medicine.manufacturer ?? '',
    category: medicine.category ?? '',
    dosage_form: medicine.dosage_form ?? '',
    strength: medicine.strength ?? '',
    unit_of_measurement: medicine.unit_of_measurement,
    barcode: medicine.barcode ?? '',
    reorder_level: medicine.reorder_level,
    target_stock: medicine.target_stock ?? '',
    is_active: medicine.is_active,
  };
}

function cleanOptional(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

export function MedicineFormModal({
  open,
  medicine,
  onClose,
  onSaved,
}: MedicineFormModalProps) {
  const isEdit = medicine !== null;
  const { showToast } = useToast();

  const [form, setForm] = useState<MedicineFormState>(() => toInitialState(medicine));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setForm(toInitialState(medicine));
      setErrors({});
      setServerError(null);
    }
  }, [open, medicine]);

  const handleClose = () => {
    if (isSubmitting) return;
    onClose();
  };

  const setField = <K extends keyof MedicineFormState>(key: K, value: MedicineFormState[K]) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    if (errors[key]) {
      setErrors((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
    }
  };

  const validate = (): Record<string, string> => {
    const next: Record<string, string> = {};
    if (!isEdit) {
      const code = form.medicine_code.trim();
      if (!code) next.medicine_code = 'Medicine code is required.';
      else if (code.length > 64) next.medicine_code = 'Maximum 64 characters.';
    }
    const name = form.name.trim();
    if (!name) next.name = 'Medicine name is required.';
    else if (name.length > 200) next.name = 'Maximum 200 characters.';

    const unit = form.unit_of_measurement.trim();
    if (!unit) next.unit_of_measurement = 'Unit of measurement is required.';
    else if (unit.length > 32) next.unit_of_measurement = 'Maximum 32 characters.';

    const reorder = form.reorder_level.trim();
    if (reorder && !DECIMAL_3_RE.test(reorder)) {
      next.reorder_level = 'Enter a non-negative quantity (up to 3 decimal places).';
    }

    const target = form.target_stock.trim();
    if (target && !DECIMAL_3_RE.test(target)) {
      next.target_stock = 'Enter a non-negative quantity (up to 3 decimal places).';
    }

    if (form.generic_name.trim().length > 200) next.generic_name = 'Maximum 200 characters.';
    if (form.brand.trim().length > 120) next.brand = 'Maximum 120 characters.';
    if (form.manufacturer.trim().length > 150) next.manufacturer = 'Maximum 150 characters.';
    if (form.category.trim().length > 100) next.category = 'Maximum 100 characters.';
    if (form.dosage_form.trim().length > 64) next.dosage_form = 'Maximum 64 characters.';
    if (form.strength.trim().length > 64) next.strength = 'Maximum 64 characters.';
    if (form.barcode.trim().length > 64) next.barcode = 'Maximum 64 characters.';

    return next;
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    setServerError(null);
    const clientErrors = validate();
    setErrors(clientErrors);
    if (Object.keys(clientErrors).length > 0) return;

    setIsSubmitting(true);
    try {
      let saved: MedicineRead;
      if (isEdit && medicine) {
        const payload: MedicineUpdate = {
          name: form.name.trim(),
          generic_name: cleanOptional(form.generic_name),
          brand: cleanOptional(form.brand),
          manufacturer: cleanOptional(form.manufacturer),
          category: cleanOptional(form.category),
          dosage_form: cleanOptional(form.dosage_form),
          strength: cleanOptional(form.strength),
          unit_of_measurement: form.unit_of_measurement.trim(),
          barcode: cleanOptional(form.barcode),
          reorder_level: form.reorder_level.trim() || '0.000',
          target_stock: cleanOptional(form.target_stock),
          is_active: form.is_active,
        };
        saved = await medicinesApi.update(medicine.id, payload);
        showToast({
          title: 'Medicine Updated',
          description: `${saved.name} (${saved.medicine_code}) saved.`,
          variant: 'success',
        });
        onSaved(saved, 'edit');
      } else {
        const payload: MedicineCreate = {
          medicine_code: form.medicine_code.trim(),
          name: form.name.trim(),
          generic_name: cleanOptional(form.generic_name),
          brand: cleanOptional(form.brand),
          manufacturer: cleanOptional(form.manufacturer),
          category: cleanOptional(form.category),
          dosage_form: cleanOptional(form.dosage_form),
          strength: cleanOptional(form.strength),
          unit_of_measurement: form.unit_of_measurement.trim(),
          barcode: cleanOptional(form.barcode),
          reorder_level: form.reorder_level.trim() || '0.000',
          target_stock: cleanOptional(form.target_stock),
          is_active: form.is_active,
        };
        saved = await medicinesApi.create(payload);
        showToast({
          title: 'Medicine Created',
          description: `${saved.name} (${saved.medicine_code}) added to catalogue.`,
          variant: 'success',
        });
        onSaved(saved, 'create');
      }
      onClose();
    } catch (err) {
      if (isApiError(err)) {
        const mapped = extractFieldErrorMap(err);
        if (err.code === 'DUPLICATE_MEDICINE_CODE') {
          mapped.medicine_code = err.message;
        }
        setErrors(mapped);
        setServerError(err.message);
      } else {
        setServerError('Unable to save medicine record. Please retry.');
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={isEdit ? 'Edit Medicine' : 'Add Medicine'}
      subtitle={
        isEdit
          ? `Update catalogue metadata for ${medicine?.medicine_code ?? ''}`
          : 'Create a new medicine entry in the master catalogue.'
      }
      maxWidthClass="max-w-2xl"
      footer={
        <>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={handleClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container-low font-label text-label-md disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="medicine-form"
            disabled={isSubmitting}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md disabled:opacity-60"
          >
            {isSubmitting && (
              <MaterialIcon name="progress_activity" size={16} className="animate-spin" />
            )}
            <span>{isSubmitting ? 'Saving...' : isEdit ? 'Save Changes' : 'Save Medicine'}</span>
          </button>
        </>
      }
    >
      <form id="medicine-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {serverError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 p-3 rounded-md bg-error-container text-on-error-container border border-error/20"
          >
            <MaterialIcon name="error" size={18} className="mt-0.5" />
            <p className="font-body text-body-sm">{serverError}</p>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <FormField id="med-name" label="Medicine Name" required error={errors.name}>
            <input
              id="med-name"
              type="text"
              disabled={isSubmitting}
              value={form.name}
              onChange={(e) => setField('name', e.target.value)}
              placeholder="e.g., Amoxicillin 500mg"
              className={errors.name ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField
            id="med-code"
            label="Medicine Code"
            required
            error={errors.medicine_code}
            hint={isEdit ? 'Medicine code cannot be modified after creation.' : undefined}
          >
            <input
              id="med-code"
              type="text"
              disabled={isEdit || isSubmitting}
              value={form.medicine_code}
              onChange={(e) => setField('medicine_code', e.target.value)}
              placeholder="e.g., MED-0104"
              className={`${errors.medicine_code ? inputErrorClasses : inputBaseClasses} font-mono disabled:opacity-65`}
            />
          </FormField>

          <FormField id="med-generic" label="Generic Name" error={errors.generic_name}>
            <input
              id="med-generic"
              type="text"
              disabled={isSubmitting}
              value={form.generic_name}
              onChange={(e) => setField('generic_name', e.target.value)}
              placeholder="e.g., Amoxicillin"
              className={errors.generic_name ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField id="med-brand" label="Brand" error={errors.brand}>
            <input
              id="med-brand"
              type="text"
              disabled={isSubmitting}
              value={form.brand}
              onChange={(e) => setField('brand', e.target.value)}
              placeholder="e.g., Amoxil"
              className={errors.brand ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField id="med-manufacturer" label="Manufacturer" error={errors.manufacturer}>
            <input
              id="med-manufacturer"
              type="text"
              disabled={isSubmitting}
              value={form.manufacturer}
              onChange={(e) => setField('manufacturer', e.target.value)}
              placeholder="e.g., Cipla"
              className={errors.manufacturer ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField id="med-category" label="Category" error={errors.category}>
            <input
              id="med-category"
              type="text"
              disabled={isSubmitting}
              value={form.category}
              onChange={(e) => setField('category', e.target.value)}
              placeholder="e.g., Antibiotic"
              className={errors.category ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField id="med-dosage" label="Dosage Form" error={errors.dosage_form}>
            <input
              id="med-dosage"
              type="text"
              list="med-dosage-suggestions"
              disabled={isSubmitting}
              value={form.dosage_form}
              onChange={(e) => setField('dosage_form', e.target.value)}
              placeholder="e.g., Capsule, Tablet, Injection"
              className={errors.dosage_form ? inputErrorClasses : inputBaseClasses}
            />
            <datalist id="med-dosage-suggestions">
              <option value="Tablet" />
              <option value="Capsule" />
              <option value="Injection" />
              <option value="Syrup" />
              <option value="Inhaler" />
            </datalist>
          </FormField>

          <FormField id="med-strength" label="Strength" error={errors.strength}>
            <input
              id="med-strength"
              type="text"
              disabled={isSubmitting}
              value={form.strength}
              onChange={(e) => setField('strength', e.target.value)}
              placeholder="e.g., 500 mg"
              className={errors.strength ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField
            id="med-unit"
            label="Unit of Measurement"
            required
            error={errors.unit_of_measurement}
          >
            <input
              id="med-unit"
              type="text"
              list="med-unit-suggestions"
              disabled={isSubmitting}
              value={form.unit_of_measurement}
              onChange={(e) => setField('unit_of_measurement', e.target.value)}
              placeholder="e.g., Tablets, Capsules, Vials"
              className={errors.unit_of_measurement ? inputErrorClasses : inputBaseClasses}
            />
            <datalist id="med-unit-suggestions">
              <option value="Tablets" />
              <option value="Capsules" />
              <option value="Vials" />
              <option value="Bottles" />
              <option value="Inhalers" />
              <option value="Units" />
            </datalist>
          </FormField>

          <FormField id="med-barcode" label="Barcode" error={errors.barcode}>
            <input
              id="med-barcode"
              type="text"
              disabled={isSubmitting}
              value={form.barcode}
              onChange={(e) => setField('barcode', e.target.value)}
              placeholder="e.g., 8901234567890"
              className={`${errors.barcode ? inputErrorClasses : inputBaseClasses} font-mono`}
            />
          </FormField>

          <FormField
            id="med-reorder"
            label="Reorder Level"
            error={errors.reorder_level}
            hint="Minimum sellable stock before low-stock alert triggers."
          >
            <input
              id="med-reorder"
              type="text"
              inputMode="decimal"
              disabled={isSubmitting}
              value={form.reorder_level}
              onChange={(e) => setField('reorder_level', e.target.value)}
              className={`${errors.reorder_level ? inputErrorClasses : inputBaseClasses} tabular-nums`}
            />
          </FormField>

          <FormField
            id="med-target"
            label="Target Stock"
            error={errors.target_stock}
            hint="Optional replenishment ceiling."
          >
            <input
              id="med-target"
              type="text"
              inputMode="decimal"
              disabled={isSubmitting}
              value={form.target_stock}
              onChange={(e) => setField('target_stock', e.target.value)}
              placeholder="Optional"
              className={`${errors.target_stock ? inputErrorClasses : inputBaseClasses} tabular-nums`}
            />
          </FormField>
        </div>

        <label className="inline-flex items-center gap-2.5 pt-1 cursor-pointer">
          <input
            type="checkbox"
            disabled={isSubmitting}
            checked={form.is_active}
            onChange={(e) => setField('is_active', e.target.checked)}
            className="rounded border-light-outline-variant text-light-primary focus:ring-turquoise"
          />
          <span className="font-body text-body-md text-light-on-surface">
            Active in master catalogue (available for purchases and dispensing)
          </span>
        </label>
      </form>
    </Modal>
  );
}
