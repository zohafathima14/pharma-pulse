import { useState, type FormEvent } from 'react';
import { FormField, inputBaseClasses } from './FormField';
import { MaterialIcon } from './MaterialIcon';
import { Modal } from './Modal';

export interface StatusConfirmModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  confirmLabel: string;
  confirmTone?: 'warning' | 'primary';
  isSubmitting?: boolean;
  error?: string | null;
  onConfirm: (reason: string | null) => Promise<void> | void;
}

export function StatusConfirmModal({
  open,
  onClose,
  title,
  description,
  confirmLabel,
  confirmTone = 'warning',
  isSubmitting = false,
  error = null,
  onConfirm,
}: StatusConfirmModalProps) {
  const [reason, setReason] = useState('');

  const handleClose = () => {
    if (isSubmitting) return;
    setReason('');
    onClose();
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;
    const cleaned = reason.trim();
    await onConfirm(cleaned || null);
    setReason('');
  };

  const confirmBtnClasses =
    confirmTone === 'warning'
      ? 'bg-warning text-on-warning hover:bg-warning/90'
      : 'bg-light-primary text-light-on-primary hover:bg-light-primary-container';

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={title}
      maxWidthClass="max-w-md"
      footer={
        <>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={handleClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container-low font-label text-label-md transition-colors duration-state-change disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="status-confirm-form"
            disabled={isSubmitting}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-md font-label text-label-md transition-colors duration-state-change disabled:opacity-60 ${confirmBtnClasses}`}
          >
            {isSubmitting && (
              <MaterialIcon name="progress_activity" size={16} className="animate-spin" />
            )}
            <span>{isSubmitting ? 'Updating...' : confirmLabel}</span>
          </button>
        </>
      }
    >
      <form id="status-confirm-form" onSubmit={handleSubmit} className="space-y-4">
        <p className="font-body text-body-md text-light-on-surface-variant">{description}</p>

        {error && (
          <div
            role="alert"
            className="flex items-start gap-2.5 p-3 rounded-md bg-error-container text-on-error-container border border-error/20"
          >
            <MaterialIcon name="error" size={18} className="mt-0.5" />
            <p className="font-body text-body-sm">{error}</p>
          </div>
        )}

        <FormField
          id="status-change-reason"
          label="Reason (Optional)"
          hint="Recorded in the immutable audit event log (max 500 characters)."
        >
          <textarea
            id="status-change-reason"
            rows={2}
            maxLength={500}
            disabled={isSubmitting}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g., Discontinued supplier contract or clinical hold"
            className={inputBaseClasses}
          />
        </FormField>
      </form>
    </Modal>
  );
}
