import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import { useAuth } from '../../auth/AuthContext';
import {
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  Modal,
  useToast,
} from '../../components/ui';

export interface ChangePasswordModalProps {
  open: boolean;
  onClose: () => void;
}

interface FormErrors {
  current_password?: string;
  new_password?: string;
  confirm_password?: string;
}

export function ChangePasswordModal({ open, onClose }: ChangePasswordModalProps) {
  const { changePassword } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errors, setErrors] = useState<FormErrors>({});
  const [serverError, setServerError] = useState<string | null>(null);

  const resetForm = () => {
    setCurrentPassword('');
    setNewPassword('');
    setConfirmPassword('');
    setErrors({});
    setServerError(null);
  };

  const handleClose = () => {
    if (isSubmitting) return;
    resetForm();
    onClose();
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    setServerError(null);
    const nextErrors: FormErrors = {};

    if (!currentPassword) {
      nextErrors.current_password = 'Current password is required.';
    }
    if (!newPassword) {
      nextErrors.new_password = 'New password is required.';
    } else if (newPassword.length < 12) {
      nextErrors.new_password = 'New password must be at least 12 characters.';
    } else if (newPassword.length > 128) {
      nextErrors.new_password = 'New password must be at most 128 characters.';
    } else if (newPassword === currentPassword) {
      nextErrors.new_password = 'New password must differ from current password.';
    }

    if (confirmPassword !== newPassword) {
      nextErrors.confirm_password = 'Confirmation password does not match.';
    }

    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }

    setIsSubmitting(true);
    try {
      const response = await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      resetForm();
      onClose();
      showToast({
        title: 'Password Updated',
        description: response.message,
        variant: 'success',
      });
      navigate('/login', { replace: true });
    } catch (error) {
      if (isApiError(error)) {
        const mapped = extractFieldErrorMap(error);
        setErrors({
          current_password: mapped.current_password,
          new_password: mapped.new_password,
        });
        setServerError(error.message);
      } else {
        setServerError('Unable to update password right now. Please retry.');
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title="Change Password"
      subtitle="Changing your password revokes all active refresh sessions."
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
            form="change-password-form"
            disabled={isSubmitting}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md transition-colors duration-state-change disabled:opacity-60"
          >
            {isSubmitting && <MaterialIcon name="progress_activity" size={16} className="animate-spin" />}
            <span>{isSubmitting ? 'Updating...' : 'Update Password'}</span>
          </button>
        </>
      }
    >
      <form id="change-password-form" onSubmit={handleSubmit} noValidate className="space-y-4">
        {serverError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 p-3 rounded-md bg-error-container text-on-error-container border border-error/20"
          >
            <MaterialIcon name="error" size={18} className="mt-0.5" />
            <p className="font-body text-body-sm">{serverError}</p>
          </div>
        )}

        <FormField
          id="cp-current-password"
          label="Current Password"
          required
          error={errors.current_password}
        >
          <input
            id="cp-current-password"
            type="password"
            autoComplete="current-password"
            disabled={isSubmitting}
            value={currentPassword}
            onChange={(e) => {
              setCurrentPassword(e.target.value);
              if (errors.current_password) {
                setErrors((prev) => ({ ...prev, current_password: undefined }));
              }
            }}
            className={errors.current_password ? inputErrorClasses : inputBaseClasses}
          />
        </FormField>

        <FormField
          id="cp-new-password"
          label="New Password"
          required
          hint="Minimum 12 characters; must differ from current password."
          error={errors.new_password}
        >
          <input
            id="cp-new-password"
            type="password"
            autoComplete="new-password"
            disabled={isSubmitting}
            value={newPassword}
            onChange={(e) => {
              setNewPassword(e.target.value);
              if (errors.new_password) {
                setErrors((prev) => ({ ...prev, new_password: undefined }));
              }
            }}
            className={errors.new_password ? inputErrorClasses : inputBaseClasses}
          />
        </FormField>

        <FormField
          id="cp-confirm-password"
          label="Confirm New Password"
          required
          error={errors.confirm_password}
        >
          <input
            id="cp-confirm-password"
            type="password"
            autoComplete="new-password"
            disabled={isSubmitting}
            value={confirmPassword}
            onChange={(e) => {
              setConfirmPassword(e.target.value);
              if (errors.confirm_password) {
                setErrors((prev) => ({ ...prev, confirm_password: undefined }));
              }
            }}
            className={errors.confirm_password ? inputErrorClasses : inputBaseClasses}
          />
        </FormField>
      </form>
    </Modal>
  );
}
