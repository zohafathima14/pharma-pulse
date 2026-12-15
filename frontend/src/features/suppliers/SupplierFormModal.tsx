import { useEffect, useState, type FormEvent } from 'react';
import { suppliersApi } from '../../api/endpoints/suppliers';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type { SupplierCreate, SupplierRead, SupplierUpdate } from '../../api/types';
import {
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  Modal,
  useToast,
} from '../../components/ui';

export interface SupplierFormModalProps {
  open: boolean;
  supplier: SupplierRead | null;
  onClose: () => void;
  onSaved: (saved: SupplierRead, mode: 'create' | 'edit') => void;
}

interface SupplierFormState {
  name: string;
  contact_person: string;
  phone: string;
  email: string;
  address: string;
  gstin: string;
  is_active: boolean;
}

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

function toInitialState(supplier: SupplierRead | null): SupplierFormState {
  if (!supplier) {
    return {
      name: '',
      contact_person: '',
      phone: '',
      email: '',
      address: '',
      gstin: '',
      is_active: true,
    };
  }
  return {
    name: supplier.name,
    contact_person: supplier.contact_person ?? '',
    phone: supplier.phone ?? '',
    email: supplier.email ?? '',
    address: supplier.address ?? '',
    gstin: supplier.gstin ?? '',
    is_active: supplier.is_active,
  };
}

function cleanOptional(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

export function SupplierFormModal({
  open,
  supplier,
  onClose,
  onSaved,
}: SupplierFormModalProps) {
  const isEdit = supplier !== null;
  const { showToast } = useToast();

  const [form, setForm] = useState<SupplierFormState>(() => toInitialState(supplier));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setForm(toInitialState(supplier));
      setErrors({});
      setServerError(null);
    }
  }, [open, supplier]);

  const handleClose = () => {
    if (isSubmitting) return;
    onClose();
  };

  const setField = <K extends keyof SupplierFormState>(key: K, value: SupplierFormState[K]) => {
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
    const name = form.name.trim();
    if (!name) next.name = 'Supplier name is required.';
    else if (name.length > 200) next.name = 'Maximum 200 characters.';

    if (form.contact_person.trim().length > 120) {
      next.contact_person = 'Maximum 120 characters.';
    }
    if (form.phone.trim().length > 32) {
      next.phone = 'Maximum 32 characters.';
    }

    const email = form.email.trim();
    if (email) {
      if (email.length > 255) next.email = 'Maximum 255 characters.';
      else if (!EMAIL_RE.test(email)) next.email = 'Invalid email address format.';
    }

    const gstin = form.gstin.trim().toUpperCase();
    if (gstin && !GSTIN_RE.test(gstin)) {
      next.gstin = 'Invalid GSTIN format (expected 15-character alphanumeric GSTIN).';
    }

    return next;
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    setServerError(null);
    const clientErrors = validate();
    setErrors(clientErrors);
    if (Object.keys(clientErrors).length > 0) return;

    const normalizedGstin = form.gstin.trim().toUpperCase() || null;

    setIsSubmitting(true);
    try {
      let saved: SupplierRead;
      if (isEdit && supplier) {
        const payload: SupplierUpdate = {
          name: form.name.trim(),
          contact_person: cleanOptional(form.contact_person),
          phone: cleanOptional(form.phone),
          email: cleanOptional(form.email)?.toLowerCase() ?? null,
          address: cleanOptional(form.address),
          gstin: normalizedGstin,
          is_active: form.is_active,
        };
        saved = await suppliersApi.update(supplier.id, payload);
        showToast({
          title: 'Supplier Updated',
          description: `${saved.name} record updated.`,
          variant: 'success',
        });
        onSaved(saved, 'edit');
      } else {
        const payload: SupplierCreate = {
          name: form.name.trim(),
          contact_person: cleanOptional(form.contact_person),
          phone: cleanOptional(form.phone),
          email: cleanOptional(form.email)?.toLowerCase() ?? null,
          address: cleanOptional(form.address),
          gstin: normalizedGstin,
          is_active: form.is_active,
        };
        saved = await suppliersApi.create(payload);
        showToast({
          title: 'Supplier Created',
          description: `${saved.name} added to supplier directory.`,
          variant: 'success',
        });
        onSaved(saved, 'create');
      }
      onClose();
    } catch (err) {
      if (isApiError(err)) {
        setErrors(extractFieldErrorMap(err));
        setServerError(err.message);
      } else {
        setServerError('Unable to save supplier record. Please retry.');
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={isEdit ? 'Edit Supplier' : 'Add Supplier'}
      subtitle="Manage pharmaceutical distributor details and optional GSTIN."
      maxWidthClass="max-w-xl"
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
            form="supplier-form"
            disabled={isSubmitting}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md disabled:opacity-60"
          >
            {isSubmitting && (
              <MaterialIcon name="progress_activity" size={16} className="animate-spin" />
            )}
            <span>{isSubmitting ? 'Saving...' : isEdit ? 'Save Changes' : 'Save Supplier'}</span>
          </button>
        </>
      }
    >
      <form id="supplier-form" onSubmit={handleSubmit} noValidate className="space-y-4">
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
          <FormField id="sup-name" label="Supplier Name" required error={errors.name}>
            <input
              id="sup-name"
              type="text"
              disabled={isSubmitting}
              value={form.name}
              onChange={(e) => setField('name', e.target.value)}
              placeholder="e.g., Apollo Healthcare Distributors"
              className={errors.name ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField
            id="sup-gstin"
            label="GSTIN"
            error={errors.gstin}
            hint="Optional 15-character Indian GSTIN (auto-uppercased)."
          >
            <input
              id="sup-gstin"
              type="text"
              maxLength={15}
              disabled={isSubmitting}
              value={form.gstin}
              onChange={(e) => setField('gstin', e.target.value.toUpperCase())}
              placeholder="e.g., 27AABCU9603R1ZM"
              className={`${errors.gstin ? inputErrorClasses : inputBaseClasses} font-mono uppercase`}
            />
          </FormField>

          <FormField id="sup-contact" label="Contact Person" error={errors.contact_person}>
            <input
              id="sup-contact"
              type="text"
              disabled={isSubmitting}
              value={form.contact_person}
              onChange={(e) => setField('contact_person', e.target.value)}
              placeholder="e.g., Priya Nair"
              className={errors.contact_person ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>

          <FormField id="sup-phone" label="Phone" error={errors.phone}>
            <input
              id="sup-phone"
              type="tel"
              disabled={isSubmitting}
              value={form.phone}
              onChange={(e) => setField('phone', e.target.value)}
              placeholder="e.g., +91 98201 11223"
              className={errors.phone ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>
        </div>

        <FormField id="sup-email" label="Email" error={errors.email}>
          <input
            id="sup-email"
            type="email"
            disabled={isSubmitting}
            value={form.email}
            onChange={(e) => setField('email', e.target.value)}
            placeholder="e.g., orders@supplier.example"
            className={errors.email ? inputErrorClasses : inputBaseClasses}
          />
        </FormField>

        <FormField id="sup-address" label="Address" error={errors.address}>
          <textarea
            id="sup-address"
            rows={2}
            disabled={isSubmitting}
            value={form.address}
            onChange={(e) => setField('address', e.target.value)}
            placeholder="Street address, city, state, PIN"
            className={errors.address ? inputErrorClasses : inputBaseClasses}
          />
        </FormField>

        <label className="inline-flex items-center gap-2.5 pt-1 cursor-pointer">
          <input
            type="checkbox"
            disabled={isSubmitting}
            checked={form.is_active}
            onChange={(e) => setField('is_active', e.target.checked)}
            className="rounded border-light-outline-variant text-light-primary focus:ring-turquoise"
          />
          <span className="font-body text-body-md text-light-on-surface">
            Active supplier (approved for new purchase orders)
          </span>
        </label>
      </form>
    </Modal>
  );
}
